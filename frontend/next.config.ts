import type { NextConfig } from "next";
import os from "os";

// Dynamically collect all active local and network interface IPs
const localIps = Object.values(os.networkInterfaces())
  .flat()
  .filter((net): net is os.NetworkInterfaceInfo => Boolean(net && !net.internal))
  .map((net) => net.address);

const allowedOrigins = [
  "localhost",
  "localhost:3000",
  "127.0.0.1",
  "127.0.0.1:3000",
  "0.0.0.0",
  "0.0.0.0:3000",
  ...localIps,
  ...localIps.map((ip) => `${ip}:3000`),
  // Also include standard private network IP patterns
  "10.244.1.33",
  "10.244.1.33:3000",
  "192.168.0.14",
  "192.168.0.14:3000",
];

const nextConfig: NextConfig = {
  // Allow LAN access for team and remote access across any network IP
  allowedDevOrigins: allowedOrigins,
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: `http://127.0.0.1:${process.env.API_PORT ?? 8000}/:path*`, // Proxy to FastAPI
      },
      {
        source: "/outputs/:path*",
        destination: `http://127.0.0.1:${process.env.API_PORT ?? 8000}/outputs/:path*`, // Proxy to FastAPI outputs
      },
      {
        source: "/uploads/:path*",
        destination: `http://127.0.0.1:${process.env.API_PORT ?? 8000}/uploads/:path*`, // Proxy to FastAPI uploads
      },
    ];
  },
};

export default nextConfig;
