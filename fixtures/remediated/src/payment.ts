import { getInvoice } from "./invoices";
export const getPaymentLabel = (id: string) => "Payment for " + getInvoice(id);
