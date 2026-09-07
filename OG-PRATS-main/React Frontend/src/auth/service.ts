import Cookies from "js-cookie";
import { apiPost } from "../api/client";
import type { AuthResponse } from "./types";

const REFRESH_COOKIE_NAME = "cms_refresh_token";
const REFRESH_COOKIE_DAYS = 14; // matches backend CMS_JWT_REFRESH_TOKEN_EXPIRE_DAYS default

export function getStoredRefreshToken(): string | null {
  return Cookies.get(REFRESH_COOKIE_NAME) ?? null;
}

export function storeRefreshToken(token: string): void {
  Cookies.set(REFRESH_COOKIE_NAME, token, {
    expires: REFRESH_COOKIE_DAYS,
    sameSite: "strict",
    secure: window.location.protocol === "https:",
  });
}

export function clearStoredRefreshToken(): void {
  Cookies.remove(REFRESH_COOKIE_NAME);
}

export async function loginRequest(usernameOrEmail: string, password: string): Promise<AuthResponse> {
  return apiPost<AuthResponse>("/auth/login", { username_or_email: usernameOrEmail, password });
}

export async function refreshRequest(refreshToken: string): Promise<AuthResponse> {
  return apiPost<AuthResponse>("/auth/refresh", { refresh_token: refreshToken });
}

export async function logoutRequest(refreshToken: string): Promise<void> {
  await apiPost<void>("/auth/logout", { refresh_token: refreshToken });
}
