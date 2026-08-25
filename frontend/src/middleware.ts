import { clerkMiddleware } from "@clerk/nextjs/server";

// Routes are public by default; pages guard themselves client-side
// (useRequireAuth -> /login renders the Clerk <SignIn /> component).
export default clerkMiddleware();

export const config = {
  matcher: [
    // Run Clerk on all non-static routes...
    "/((?!_next/static|_next/image|favicon.ico|.*\\..*).*)",
    "/(api|trpc)(.*)",
    // ...plus Clerk's auto-proxy path
    "/__clerk/:path*",
  ],
};
