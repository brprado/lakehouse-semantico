-- Schema of the store's database (OLTP, 3NF). Same shape the real store has; filled by generator/.
-- Runs once, on the first start of an empty loja-db volume.

-- updated_at is the watermark the lakehouse uses to load changes (lesson 3). If the application
-- forgets to bump it on an UPDATE, this trigger does it, so no change is ever invisible to the load.
CREATE FUNCTION touch_updated_at() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.updated_at IS NOT DISTINCT FROM OLD.updated_at THEN
    NEW.updated_at := now();
  END IF;
  RETURN NEW;
END $$;

CREATE TABLE customers (
  id           integer PRIMARY KEY,
  email        text        NOT NULL,           -- PII: hashed on the way into the lakehouse
  name         text        NOT NULL,           -- PII: dropped
  cpf          text,                           -- PII: dropped
  phone        text,                           -- PII: dropped
  address_line text,                           -- PII: dropped
  city         text        NOT NULL,           -- overwritten when the customer moves (trap 5)
  uf           char(2)     NOT NULL,
  created_at   timestamptz NOT NULL,
  updated_at   timestamptz NOT NULL
);

CREATE TABLE products (
  id         integer PRIMARY KEY,
  name       text        NOT NULL,
  category   text        NOT NULL CHECK (category IN ('biquini', 'maio', 'saida_de_praia', 'acessorio')),
  created_at timestamptz NOT NULL,
  updated_at timestamptz NOT NULL
);

CREATE TABLE product_variants (
  id         integer PRIMARY KEY,
  product_id integer       NOT NULL REFERENCES products(id),
  sku        text          NOT NULL UNIQUE,
  size       text          NOT NULL CHECK (size IN ('P', 'M', 'G', 'GG', 'U')),
  color      text          NOT NULL,
  price      numeric(10,2) NOT NULL,
  created_at timestamptz   NOT NULL,
  updated_at timestamptz   NOT NULL
);

CREATE TABLE orders (
  id            integer PRIMARY KEY,
  customer_id   integer       NOT NULL REFERENCES customers(id),
  status        text          NOT NULL CHECK (status IN ('pending', 'paid', 'shipped', 'delivered', 'cancelled')),
  coupon_code   text,
  discount      numeric(10,2) NOT NULL DEFAULT 0,
  shipping_cost numeric(10,2) NOT NULL DEFAULT 0,
  total         numeric(10,2) NOT NULL,        -- items - discount + shipping (trap 7: not "revenue")
  ship_city     text          NOT NULL,
  ship_uf       char(2)       NOT NULL,
  created_at    timestamptz   NOT NULL,
  updated_at    timestamptz   NOT NULL
);

CREATE TABLE order_items (
  id         integer PRIMARY KEY,
  order_id   integer       NOT NULL REFERENCES orders(id),
  variant_id integer       NOT NULL REFERENCES product_variants(id),
  quantity   integer       NOT NULL CHECK (quantity > 0),
  unit_price numeric(10,2) NOT NULL,           -- price at purchase time, not today's price
  created_at timestamptz   NOT NULL,
  updated_at timestamptz   NOT NULL
);

CREATE TABLE payments (
  id                 integer PRIMARY KEY,
  order_id           integer       NOT NULL REFERENCES orders(id),
  gateway_payment_id text          NOT NULL,   -- NOT unique: a retried webhook inserts it twice (trap 4)
  method             text          NOT NULL CHECK (method IN ('pix', 'credit_card')),
  status             text          NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'expired', 'refunded')),
  amount             numeric(10,2) NOT NULL,
  fee                numeric(10,2) NOT NULL DEFAULT 0,
  paid_at            timestamptz,
  created_at         timestamptz   NOT NULL,
  updated_at         timestamptz   NOT NULL
);

CREATE TABLE returns (
  id            integer PRIMARY KEY,
  order_item_id integer       NOT NULL REFERENCES order_items(id),
  quantity      integer       NOT NULL CHECK (quantity > 0),
  reason        text          NOT NULL CHECK (reason IN ('tamanho', 'defeito', 'arrependimento')),
  status        text          NOT NULL CHECK (status IN ('requested', 'refunded')),
  refund_amount numeric(10,2) NOT NULL,
  created_at    timestamptz   NOT NULL,
  updated_at    timestamptz   NOT NULL
);

CREATE INDEX ON orders (customer_id);
CREATE INDEX ON order_items (order_id);
CREATE INDEX ON payments (order_id);
CREATE INDEX ON returns (order_item_id);

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['customers','products','product_variants','orders','order_items','payments','returns'] LOOP
    EXECUTE format('CREATE INDEX ON %I (updated_at)', t);
    EXECUTE format('CREATE TRIGGER touch BEFORE UPDATE ON %I FOR EACH ROW EXECUTE FUNCTION touch_updated_at()', t);
  END LOOP;
END $$;
