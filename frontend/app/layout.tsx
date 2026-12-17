import type { Metadata } from "next";
import { Schibsted_Grotesk, STIX_Two_Text, IBM_Plex_Mono } from "next/font/google";
import "./globals.css";
import { AuthProvider } from "@/lib/auth";
import { ThemeProvider, themeInitScript } from "@/lib/theme";
import { ToastProvider } from "@/components/Toast";
import { ServerWaking } from "@/components/ServerWaking";

// UI + display face: a sharp editorial grotesk — newsroom register, not startup.
const schibsted = Schibsted_Grotesk({ variable: "--font-schibsted", subsets: ["latin"] });
// Reading face for answers: designed for scientific publishing, harmonizes with KaTeX.
const stix = STIX_Two_Text({ variable: "--font-stix", subsets: ["latin"] });
// Utility mono: citation tags, scores, trace metadata.
const plexMono = IBM_Plex_Mono({
  variable: "--font-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

const SITE_URL = "https://studymatewc.vercel.app";
const TITLE = "StudyMate - Grounded AI study workspace";
const DESCRIPTION =
  "Upload notes, scans, and past papers, then ask questions with answers grounded in your own material and cited to exact pages.";

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: TITLE,
  description: DESCRIPTION,
  openGraph: {
    title: TITLE,
    description: DESCRIPTION,
    url: SITE_URL,
    siteName: "StudyMate",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: TITLE,
    description: DESCRIPTION,
  },
};

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html
      lang="en"
      suppressHydrationWarning // The pre-paint theme script may add the dark class.
      className={`${schibsted.variable} ${stix.variable} ${plexMono.variable} h-full antialiased`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeInitScript }} />
      </head>
      <body className="min-h-full flex flex-col">
        <ThemeProvider>
          <AuthProvider>
            <ToastProvider>
              <ServerWaking />
              {children}
            </ToastProvider>
          </AuthProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
