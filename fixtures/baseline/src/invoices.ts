import { getPaymentLabel } from "./payment";
export const getInvoice = (id: string) => "Invoice " + id;
export const getInvoicePreview = (id: string) => getPaymentLabel(id);
