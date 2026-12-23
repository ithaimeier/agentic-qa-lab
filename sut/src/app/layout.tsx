import type { Metadata } from "next";
import { cookies } from "next/headers";
import "./globals.css";
import CartHydration from "@/components/CartHydration";
import Header from "@/components/Header";
import { FaultsProvider } from "@/components/FaultsProvider";
import { FAULT_COOKIE, parseFaults } from "@/lib/faults";

export const metadata: Metadata = {
  title: "E-Shop",
  description: "Demo shop used as the system under test for agentic QA",
};

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  const cookieStore = await cookies();
  const faults = parseFaults(
    process.env.FAULTS,
    cookieStore.get(FAULT_COOKIE)?.value,
  );

  return (
    <html lang="en">
      <body className="font-sans">
        <FaultsProvider faults={faults}>
          <CartHydration />
          <Header />
          <main className="min-h-screen bg-gray-50">{children}</main>
        </FaultsProvider>
      </body>
    </html>
  );
}
