/** Where visitors write for help, refunds and payment receipts (the owner page can override it). */
export const SUPPORT_EMAIL = "supportflowrader@gmail.com";

/** "flowradar_support" or "@flowradar_support" -> the t.me link. */
export function telegramUrl(username: string): string {
  return `https://t.me/${username.replace(/^@/, "")}`;
}
