import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Allow LAN access for team development
  allowedDevOrigins: [
    "localhost:3000",
    "127.0.0.1:3000",
    "192.168.0.14:3000",
    "192.168.0.14",
    "localhost",
    "127.0.0.1",
  ],
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "http://127.0.0.1:8000/:path*", // Proxy to FastAPI
      },
      {
        source: "/outputs/:path*",
        destination: "http://127.0.0.1:8000/outputs/:path*", // Proxy to FastAPI outputs
      },
      {
        source: "/uploads/:path*",
        destination: "http://127.0.0.1:8000/uploads/:path*", // Proxy to FastAPI uploads
      },
    ];
  },
};

export default nextConfig;
