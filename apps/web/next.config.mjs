/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async rewrites() {
    // Proxies browser calls to the FastAPI backend so the SPA can call
    // relative paths like /api/... in both dev and prod, without CORS.
    // Override the target with NEXT_PUBLIC_API_BASE if the backend runs
    // on a different host/port than http://127.0.0.1:8765.
    const target = process.env.API_PROXY_TARGET || "http://127.0.0.1:8765";
    return [{ source: "/api/:path*", destination: `${target}/api/:path*` }];
  },
};
export default nextConfig;
