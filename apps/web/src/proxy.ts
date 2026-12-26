import { createServerClient } from "@supabase/ssr";
import { NextResponse, type NextRequest } from "next/server";

const PUBLIC_PATHS = ["/login", "/signup", "/reset-password", "/auth/callback", "/invite", "/share", "/pas", "/api/cron", "/api/gps", "/panel", "/api/panel"];

// Obnoví reláciu Supabase pri každej navigácii a neprihláseného používateľa presmeruje na prihlásenie.
export async function proxy(request: NextRequest) {
  let response = NextResponse.next({ request });
  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll();
        },
        setAll(cookiesToSet, headers) {
          for (const { name, value } of cookiesToSet) request.cookies.set(name, value);
          response = NextResponse.next({ request });
          for (const { name, value, options } of cookiesToSet) response.cookies.set(name, value, options);
          for (const [k, v] of Object.entries(headers ?? {})) response.headers.set(k, v);
        },
      },
    },
  );

  const { data } = await supabase.auth.getClaims();
  const path = request.nextUrl.pathname;
  const isPublic = path === "/" ? false : PUBLIC_PATHS.some((p) => path === p || path.startsWith(p + "/"));
  const isApi = path.startsWith("/api/");
  if (!data?.claims && !isPublic) {
    // Volanie z aplikácie (synchronizácia skladu) potrebuje chybu, nie presmerovanie na stránku prihlásenia.
    if (isApi) return NextResponse.json({ detail: "Prihláste sa, prosím." }, { status: 401 });
    const url = request.nextUrl.clone();
    url.pathname = "/login";
    url.search = "";
    if (path !== "/") url.searchParams.set("next", path + request.nextUrl.search);
    return NextResponse.redirect(url);
  }
  // Používateľ s nastaveným 2FA, ktorý ešte nezadal kód: najprv overenie. (Vynucuje to aj databáza; toto je iba navigácia.)
  if (data?.claims && !isPublic && path !== "/mfa" && data.claims.aal !== "aal2") {
    const { data: aal } = await supabase.auth.mfa.getAuthenticatorAssuranceLevel();
    if (aal?.nextLevel === "aal2" && aal.currentLevel !== "aal2") {
      if (isApi) return NextResponse.json({ detail: "Dokončite dvojfaktorové overenie." }, { status: 401 });
      const url = request.nextUrl.clone();
      url.pathname = "/mfa";
      url.search = "";
      if (path !== "/") url.searchParams.set("next", path + request.nextUrl.search);
      return NextResponse.redirect(url);
    }
  }
  return response;
}

export const config = {
  matcher: ["/((?!_next/static|_next/image|favicon.ico|manifest.webmanifest|sw\\.js|icons/|.*\\.(?:svg|png|jpg|jpeg|webp|ico|wasm|glb|mp4|webm|woff2)$).*)"],
};
