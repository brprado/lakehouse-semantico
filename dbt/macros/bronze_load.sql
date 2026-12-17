{#
  Batch load of one table of the store into bronze (lesson 3, ADR 0003).
  - Watermark: rows whose updated_at is newer than what bronze has, minus a 3-day lookback
    (a transaction can commit after a later updated_at was already read).
  - Idempotent: MERGE on (id, updated_at), so the lookback never duplicates a version.
  - Bronze keeps every version it saw: the history the OLTP database overwrites.
#}
{% macro bronze_load(table, select_list='*', lookback_days=3) %}
select
    {{ select_list }},
    cast(current_timestamp as timestamp(6) with time zone) as _loaded_at,
    '{{ invocation_id }}' as _batch_id
from {{ source('store', table) }}
{% if is_incremental() %}
where updated_at > (select max(updated_at) from {{ this }}) - interval '{{ lookback_days }}' day
{% endif %}
{% endmacro %}
