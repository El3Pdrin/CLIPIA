export const config = {
  brandName: process.env.NEXT_PUBLIC_BRAND_NAME || "CLIPIA",
  apiUrl: (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1").replace(/\/$/, ""),
} as const;

export const BRAND = config.brandName;
