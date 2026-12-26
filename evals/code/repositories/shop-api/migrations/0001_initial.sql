CREATE TABLE products (id serial PRIMARY KEY, name text NOT NULL, price integer NOT NULL, stock integer NOT NULL);
CREATE TABLE orders (
    id serial PRIMARY KEY,
    user_id integer NOT NULL,
    product_id integer NOT NULL REFERENCES products (id),
    quantity integer NOT NULL,
    status text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE wallets (user_id integer PRIMARY KEY, balance integer NOT NULL);
CREATE TABLE loyalty (user_id integer PRIMARY KEY, points integer NOT NULL DEFAULT 0);
