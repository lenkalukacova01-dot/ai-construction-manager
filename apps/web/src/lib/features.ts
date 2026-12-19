import "server-only";

/** Prihlásenie cez Google sa zobrazí až po nastavení poskytovateľa v Supabase (AUTH_GOOGLE_ENABLED=true). */
export function googleAuthEnabled(): boolean {
  return process.env.AUTH_GOOGLE_ENABLED === "true";
}
