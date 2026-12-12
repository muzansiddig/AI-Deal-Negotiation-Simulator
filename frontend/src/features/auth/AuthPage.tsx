import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useForm } from "react-hook-form";
import { zodResolver } from "@hookform/resolvers/zod";
import { z } from "zod";
import { useTranslation } from "react-i18next";
import { Building2, Globe } from "lucide-react";
import { apiRequest } from "@/lib/apiClient";
import { useAuthStore } from "@/lib/authStore";
import type { AuthResponse } from "@/lib/types";
import { setAppLanguage, type SupportedLanguage } from "@/i18n";
import { Alert, Button, Card, Input } from "@/components/ui";

const loginSchema = z.object({
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(1, "Password is required"),
});

const registerSchema = z.object({
  full_name: z.string().min(2, "Full name must be at least 2 characters"),
  organization_name: z.string().min(2, "Company name must be at least 2 characters"),
  email: z.string().email("Enter a valid email address"),
  password: z.string().min(8, "Password must be at least 8 characters"),
});

type LoginForm = z.infer<typeof loginSchema>;
type RegisterForm = z.infer<typeof registerSchema>;

export function AuthPage() {
  const [mode, setMode] = useState<"login" | "register">("register");
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const navigate = useNavigate();
  const { t, i18n } = useTranslation();
  const currentLang: SupportedLanguage = i18n.language === "ar" ? "ar" : "en";
  const setSession = useAuthStore((s) => s.setSession);

  const loginForm = useForm<LoginForm>({ resolver: zodResolver(loginSchema) });
  const registerForm = useForm<RegisterForm>({ resolver: zodResolver(registerSchema) });

  const handleAuthSuccess = (res: AuthResponse) => {
    setSession({
      user: res.user,
      organizations: res.organizations,
      activeOrganizationId: res.active_organization_id,
      accessToken: res.access_token,
      refreshToken: res.refresh_token,
    });
    navigate("/");
  };

  const onLogin = async (values: LoginForm) => {
    setErrorMsg(null);
    try {
      const res = await apiRequest<AuthResponse>("/auth/login", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify(values),
      });
      handleAuthSuccess(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Login failed");
    }
  };

  const onRegister = async (values: RegisterForm) => {
    setErrorMsg(null);
    try {
      const res = await apiRequest<AuthResponse>("/auth/register", {
        method: "POST",
        skipAuth: true,
        body: JSON.stringify(values),
      });
      handleAuthSuccess(res);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Registration failed");
    }
  };

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 px-4 py-12">
      <Card className="w-full max-w-md space-y-5">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-teal-500 text-white">
              <Building2 className="h-6 w-6" aria-hidden="true" />
            </div>
            <div>
              <h1 className="text-lg font-bold text-white">{t("brand.name")}</h1>
              <p className="text-xs text-slate-400">{t("brand.tagline")}</p>
            </div>
          </div>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            onClick={() => setAppLanguage(currentLang === "ar" ? "en" : "ar")}
            aria-label={t("nav.language")}
            data-testid="auth-language-switcher"
          >
            <Globe className="h-3.5 w-3.5" aria-hidden="true" />
            {currentLang === "ar" ? t("nav.switchToEn") : t("nav.switchToAr")}
          </Button>
        </div>

        <div className="grid grid-cols-2 gap-2">
          <Button
            type="button"
            variant={mode === "register" ? "primary" : "ghost"}
            onClick={() => {
              setMode("register");
              setErrorMsg(null);
              loginForm.reset();
            }}
          >
            {t("auth.registerCompany")}
          </Button>
          <Button
            type="button"
            variant={mode === "login" ? "primary" : "ghost"}
            onClick={() => {
              setMode("login");
              setErrorMsg(null);
              registerForm.reset();
            }}
          >
            {t("auth.signIn")}
          </Button>
        </div>

        {errorMsg && <Alert variant="error" message={errorMsg} />}

        {mode === "register" ? (
          <form key="register-form" onSubmit={registerForm.handleSubmit(onRegister)} className="space-y-3.5">
            <div>
              <label htmlFor="reg-org" className="mb-1 block text-xs font-medium text-slate-300">
                {t("auth.companyName")}
              </label>
              <Input
                id="reg-org"
                placeholder="Acme Industrial Ltd."
                {...registerForm.register("organization_name")}
              />
              {registerForm.formState.errors.organization_name && (
                <p className="mt-1 text-xs text-rose-400">
                  {registerForm.formState.errors.organization_name.message}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="reg-name" className="mb-1 block text-xs font-medium text-slate-300">
                {t("auth.fullName")}
              </label>
              <Input id="reg-name" placeholder="Jane Doe" {...registerForm.register("full_name")} />
              {registerForm.formState.errors.full_name && (
                <p className="mt-1 text-xs text-rose-400">
                  {registerForm.formState.errors.full_name.message}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="reg-email" className="mb-1 block text-xs font-medium text-slate-300">
                {t("auth.workEmail")}
              </label>
              <Input
                id="reg-email"
                type="email"
                placeholder="jane@acme.com"
                {...registerForm.register("email")}
              />
              {registerForm.formState.errors.email && (
                <p className="mt-1 text-xs text-rose-400">
                  {registerForm.formState.errors.email.message}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="reg-pass" className="mb-1 block text-xs font-medium text-slate-300">
                {t("auth.password")}
              </label>
              <Input
                id="reg-pass"
                type="password"
                placeholder="Min. 8 characters"
                {...registerForm.register("password")}
              />
              {registerForm.formState.errors.password && (
                <p className="mt-1 text-xs text-rose-400">
                  {registerForm.formState.errors.password.message}
                </p>
              )}
            </div>
            <Button
              type="submit"
              className="w-full"
              disabled={registerForm.formState.isSubmitting}
            >
              {registerForm.formState.isSubmitting
                ? t("auth.creatingWorkspace")
                : t("auth.createOrganization")}
            </Button>
          </form>
        ) : (
          <form key="login-form" onSubmit={loginForm.handleSubmit(onLogin)} className="space-y-3.5">
            <div>
              <label htmlFor="login-email" className="mb-1 block text-xs font-medium text-slate-300">
                {t("auth.email")}
              </label>
              <Input
                id="login-email"
                type="email"
                placeholder="jane@acme.com"
                {...loginForm.register("email")}
              />
              {loginForm.formState.errors.email && (
                <p className="mt-1 text-xs text-rose-400">
                  {loginForm.formState.errors.email.message}
                </p>
              )}
            </div>
            <div>
              <label htmlFor="login-pass" className="mb-1 block text-xs font-medium text-slate-300">
                {t("auth.password")}
              </label>
              <Input id="login-pass" type="password" {...loginForm.register("password")} />
              {loginForm.formState.errors.password && (
                <p className="mt-1 text-xs text-rose-400">
                  {loginForm.formState.errors.password.message}
                </p>
              )}
            </div>
            <Button
              type="submit"
              className="w-full"
              disabled={loginForm.formState.isSubmitting}
            >
              {loginForm.formState.isSubmitting ? t("auth.signingIn") : t("auth.signIn")}
            </Button>
          </form>
        )}
      </Card>
    </main>
  );
}
