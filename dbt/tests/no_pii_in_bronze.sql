-- depends_on: {{ ref('bronze_customers') }}
-- depends_on: {{ ref('bronze_products') }}
-- LGPD guard: fails if any bronze table has a column that carries personal data.
-- "name" is personal only in customers (products.name is the product's name).
select table_name, column_name
from {{ target.database }}.information_schema.columns
where table_schema = 'bronze'
  and (column_name in ('email', 'cpf', 'phone', 'address_line')
       or (table_name = 'customers' and column_name = 'name'))
