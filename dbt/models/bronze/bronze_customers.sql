{{ config(alias='customers') }}
{#
  LGPD at the door: name, cpf, phone and address never enter the lakehouse.
  The email becomes a salted hash of its normalized form: it still joins two accounts of the same
  person (trap 6), and nobody can reverse it without the salt (kept in .env, out of git).
#}
{{ bronze_load('customers', select_list="
    id,
    lower(to_hex(sha256(to_utf8(lower(trim(email)) || '" ~ env_var('PII_SALT') ~ "')))) as email_hash,
    city,
    uf,
    created_at,
    updated_at") }}
