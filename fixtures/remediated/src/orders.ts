const sections = [
  "customer", "delivery", "pricing", "discounts", "tax",
  "inventory", "payment", "notes", "routing", "packaging",
  "tracking", "confirmation", "warranty", "returns", "audit",
  "support", "fulfillment", "billing", "handoff", "archive",
];

function enabled(section: string) {
  return Boolean(process.env["ORDER_" + section.toUpperCase()]);
}

export function buildOrderSummary() {
  return sections.filter(enabled).join(" / ");
}
