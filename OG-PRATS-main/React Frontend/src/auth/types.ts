export interface AuthUser {
  id: string;
  username: string;
  full_name: string;
  role: "admin" | "analyst" | "m_admin";
}

export interface AuthResponse {
  access_token: string;
  refresh_token: string;
  user: AuthUser;
}
