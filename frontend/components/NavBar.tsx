"use client";
// Top navigation: brand, links, theme toggle, profile link and log out.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAuth } from "@/lib/auth";
import { useTheme } from "@/lib/theme";
import { IconHome, IconChart, IconSun, IconMoon, IconLogOut } from "./icons";
import { StudyMateMark } from "./StudyMateLogo";

export function NavBar() {
  const { user, logout } = useAuth();
  const { theme, toggle } = useTheme();
  const pathname = usePathname();

  const initials = (user?.name || user?.email || "?").trim()[0]?.toUpperCase() ?? "?";

  const links = [
    { href: "/dashboard", label: "Dashboard", icon: IconHome },
    { href: "/benchmark", label: "Benchmark", icon: IconChart },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-(--hairline) bg-background/90 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-7xl items-center justify-between px-3 sm:px-4">
        <div className="flex items-center gap-5">
          <Link href="/dashboard" aria-label="StudyMate dashboard" className="group flex items-center gap-2.5 rounded-md">
            <span className="grid h-8 w-8 place-items-center rounded-md bg-btn text-on-btn">
              <StudyMateMark size={17} />
            </span>
            <span className="font-display text-[15px] font-semibold tracking-tight text-foreground">
              StudyMate
            </span>
          </Link>
          {/* On phones the links collapse to icon-only (with aria-labels) instead
              of disappearing — Benchmark used to be unreachable on mobile. */}
          <nav className="flex items-center gap-1">
            {links.map(({ href, label, icon: Icon }) => {
              const active = pathname === href || pathname.startsWith(href + "/");
              return (
                <Link
                  key={href}
                  href={href}
                  aria-label={label}
                  aria-current={active ? "page" : undefined}
                  // Active link: a short marker underline sitting on the nav's
                  // bottom rule — the highlighter marks where you are.
                  className={`flex h-14 items-center gap-1.5 px-2.5 text-sm font-medium transition-colors sm:px-3 ${
                    active
                      ? "text-foreground shadow-[inset_0_-2px_0_var(--mark)]"
                      : "text-primary-3 hover:text-foreground"
                  }`}
                >
                  <Icon size={16} />
                  <span className="hidden sm:inline">{label}</span>
                </Link>
              );
            })}
          </nav>
        </div>
        <div className="flex items-center gap-1">
          <button
            onClick={toggle}
            title={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            aria-label={theme === "dark" ? "Switch to light mode" : "Switch to dark mode"}
            className="grid h-9 w-9 cursor-pointer place-items-center rounded-lg text-primary-3 transition-colors hover:bg-(--soft) hover:text-foreground"
          >
            {theme === "dark" ? <IconSun size={18} /> : <IconMoon size={18} />}
          </button>
          <Link
            href="/profile"
            className="flex items-center gap-2 rounded-lg py-1 pl-1 pr-2.5 transition-colors hover:bg-(--soft)"
            title="Profile & settings"
            aria-label="Profile and settings"
            aria-current={pathname === "/profile" ? "page" : undefined}
          >
            {user?.picture ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={user.picture}
                alt=""
                className="h-7 w-7 rounded-full object-cover ring-1 ring-hairline"
              />
            ) : (
              <span className="grid h-7 w-7 place-items-center rounded-full bg-btn text-xs font-semibold text-on-btn ring-1 ring-hairline">
                {initials}
              </span>
            )}
            <span className="hidden max-w-30 truncate text-sm font-medium text-foreground sm:inline">
              {user?.name || user?.email}
            </span>
          </Link>
          <button
            onClick={() => {
              // Hard redirect (not router.replace), once the server has cleared
              // the refresh cookie: a full reload wipes all in-memory state, so
              // no cached or back-button view can keep you "logged in".
              void logout().then(() => {
                window.location.href = "/login";
              });
            }}
            title="Log out"
            aria-label="Log out"
            className="grid h-9 w-9 cursor-pointer place-items-center rounded-lg text-primary-3 transition-colors hover:bg-(--pen)/10 hover:text-pen"
          >
            <IconLogOut size={18} />
          </button>
        </div>
      </div>
    </header>
  );
}
