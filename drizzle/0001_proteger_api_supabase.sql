-- Activa Row Level Security en todas las tablas, sin políticas.
-- Así la API automática de Supabase (anon / publishable key) no puede leer ni escribir nada.
-- La app se conecta como el dueño de las tablas (postgres), que no se ve afectado.
ALTER TABLE "clients" ENABLE ROW LEVEL SECURITY;--> statement-breakpoint
ALTER TABLE "editors" ENABLE ROW LEVEL SECURITY;--> statement-breakpoint
ALTER TABLE "pieces" ENABLE ROW LEVEL SECURITY;--> statement-breakpoint
ALTER TABLE "status_events" ENABLE ROW LEVEL SECURITY;--> statement-breakpoint
ALTER TABLE "feedback" ENABLE ROW LEVEL SECURITY;--> statement-breakpoint
ALTER TABLE "settings" ENABLE ROW LEVEL SECURITY;--> statement-breakpoint
ALTER TABLE "summaries" ENABLE ROW LEVEL SECURITY;
