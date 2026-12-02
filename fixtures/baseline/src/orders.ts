export function buildOrderSummary() {
  const sections: string[] = [];
  if (process.env.ORDER_CUSTOMER) {
    sections.push("customer");
  }
  if (process.env.ORDER_DELIVERY) {
    sections.push("delivery");
  }
  if (process.env.ORDER_PRICING) {
    sections.push("pricing");
  }
  if (process.env.ORDER_DISCOUNTS) {
    sections.push("discounts");
  }
  if (process.env.ORDER_TAX) {
    sections.push("tax");
  }
  if (process.env.ORDER_INVENTORY) {
    sections.push("inventory");
  }
  if (process.env.ORDER_PAYMENT) {
    sections.push("payment");
  }
  if (process.env.ORDER_NOTES) {
    sections.push("notes");
  }
  if (process.env.ORDER_ROUTING) {
    sections.push("routing");
  }
  if (process.env.ORDER_PACKAGING) {
    sections.push("packaging");
  }
  if (process.env.ORDER_TRACKING) {
    sections.push("tracking");
  }
  if (process.env.ORDER_CONFIRMATION) {
    sections.push("confirmation");
  }
  if (process.env.ORDER_WARRANTY) {
    sections.push("warranty");
  }
  if (process.env.ORDER_RETURNS) {
    sections.push("returns");
  }
  if (process.env.ORDER_AUDIT) {
    sections.push("audit");
  }
  if (process.env.ORDER_SUPPORT) {
    sections.push("support");
  }
  if (process.env.ORDER_FULFILLMENT) {
    sections.push("fulfillment");
  }
  if (process.env.ORDER_BILLING) {
    sections.push("billing");
  }
  if (process.env.ORDER_HANDOFF) {
    sections.push("handoff");
  }
  if (process.env.ORDER_ARCHIVE) {
    sections.push("archive");
  }
  return sections.join(' / ');
}
