/**
 * Schema pane placeholder for the bundled demo database.
 *
 * These tables mirror `infra/postgres/demo.sql`, which is what the local
 * `deeptune_target` database contains. They are only shown before a live
 * introspection payload arrives; the values are display metadata, not a
 * contract. Keep them in sync with the seed script so the demo query and the
 * tree cannot contradict each other.
 */

export type SchemaColumn = {
  name: string;
  type: string;
  pk?: boolean;
  indexed?: boolean;
};

export type SchemaTable = {
  name: string;
  columns: SchemaColumn[];
};

export const schema: SchemaTable[] = [
  {
    name: "orders",
    columns: [
      { name: "id", type: "int8", pk: true },
      { name: "customer_id", type: "int8" },
      { name: "status", type: "text" },
      { name: "total_cents", type: "int4" },
      { name: "created_at", type: "timestamptz" },
    ],
  },
  {
    name: "customers",
    columns: [
      { name: "id", type: "int8", pk: true },
      { name: "email", type: "text", indexed: true },
      { name: "country", type: "text" },
      { name: "created_at", type: "timestamptz" },
    ],
  },
  {
    name: "products",
    columns: [
      { name: "id", type: "int8", pk: true },
      { name: "sku", type: "text", indexed: true },
      { name: "name", type: "text" },
      { name: "category", type: "text" },
      { name: "price_cents", type: "int4" },
    ],
  },
  {
    name: "order_items",
    columns: [
      { name: "id", type: "int8", pk: true },
      { name: "order_id", type: "int8" },
      { name: "product_id", type: "int8" },
      { name: "quantity", type: "int4" },
      { name: "unit_cents", type: "int4" },
    ],
  },
];

export const initiallyOpen: Record<string, boolean> = {
  orders: true,
  customers: true,
  products: false,
  order_items: false,
};
