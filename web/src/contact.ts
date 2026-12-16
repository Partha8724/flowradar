/** Where visitors write for help, refunds and payment receipts (the owner page can override it). */
export const SUPPORT_EMAIL = "support@flowradar.dpdns.org"; // same default as SUPPORT_EMAIL on the server

/** "flowradar_support" or "@flowradar_support" -> the t.me link. */
export function telegramUrl(username: string): string {
  return `https://t.me/${username.replace(/^@/, "")}`;
}
