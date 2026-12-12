import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const API_BASE = process.env.E2E_API_URL || "http://localhost:8001/api/v1";
const CAPTURE_SCREENSHOTS = process.env.CAPTURE_SCREENSHOTS === "1";
const ASSETS_DIR = path.resolve(__dirname, "../../docs/assets");

test.describe("NexaNegotiation E2E Journey, Arabic RTL & Axe Accessibility", () => {
  test("full procurement journey: register, create deal, ingest offer, suggest, approve, send, verify analytics", async ({
    page,
    request,
  }) => {
    const uniq = `${Date.now()}-${Math.floor(Math.random() * 10000)}`;
    const email = `e2e-${uniq}@acme-buyer.example`;
    const password = "Password123!";
    const orgName = `Acme Procurement ${uniq}`;

    // 1. Register new tenant through the UI
    await page.goto("/auth");
    await page.getByLabel(/Company Name/i).fill(orgName);
    await page.getByLabel(/Full Name/i).fill("Amina Buyer");
    await page.getByLabel(/Work Email/i).fill(email);
    await page.getByLabel(/Password/i).fill(password);
    await page.getByRole("button", { name: /Create Organization/i }).click();

    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByText("NexaNegotiation").first()).toBeVisible();

    // Extract authenticated session token & orgId from Zustand persist localStorage
    const session = await page.evaluate(() => {
      const raw = window.localStorage.getItem("nexanegotiation-auth-v1");
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed?.state ?? parsed;
    });
    expect(session?.accessToken).toBeTruthy();
    expect(session?.activeOrganizationId).toBeTruthy();

    const apiHeaders = {
      Authorization: `Bearer ${session.accessToken}`,
      "X-Organization-Id": session.activeOrganizationId,
    };

    // 2. Create supplier customer + KB doc + Deal + Negotiation Session
    const custRes = await request.post(`${API_BASE}/customers`, {
      headers: apiHeaders,
      data: { display_name: "Gulf Industrial Valves", email: "quotes@gulfvalves.example" },
    });
    expect(custRes.status()).toBe(201);
    const customer = await custRes.json();

    const kbRes = await request.post(`${API_BASE}/knowledge/documents`, {
      headers: apiHeaders,
      data: {
        title: "Valve Pricing Policy",
        source_type: "MANUAL",
        content: "Approved unit price ceiling is 320 USD with NET-30 payment terms and 24 months warranty.",
      },
    });
    expect(kbRes.status()).toBe(201);

    const dealRes = await request.post(`${API_BASE}/deals`, {
      headers: apiHeaders,
      data: {
        customer_id: customer.id,
        title: "Q4 Industrial Valves Supply",
        deal_type: "B2B_PROCUREMENT",
        our_role: "BUYER",
        currency: "USD",
        issues: [
          {
            issue_key: "unit_price",
            label: "Unit Price (USD)",
            issue_type: "NUMERIC",
            direction: "LOWER_IS_BETTER",
            weight: 0.7,
            utility_curve: "LINEAR",
            target_value: 280,
            reservation_value: 320,
            hard_min: 200,
            hard_max: 320,
          },
          {
            issue_key: "payment_terms",
            label: "Payment Terms",
            issue_type: "CATEGORICAL",
            direction: "HIGHER_IS_BETTER",
            weight: 0.3,
            utility_curve: "CATEGORICAL",
            target_value: "NET-45",
            reservation_value: "NET-15",
            curve_params: { scores: { "NET-15": 0.2, "NET-30": 0.7, "NET-45": 1.0 } },
          },
        ],
      },
    });
    expect(dealRes.status()).toBe(201);
    const deal = await dealRes.json();

    const sessRes = await request.post(`${API_BASE}/deals/${deal.id}/negotiations`, {
      headers: apiHeaders,
      data: { mode: "LIVE", batna_utility: 0.3, batna_description: "Alternative supplier at 315 USD", max_rounds: 6 },
    });
    expect(sessRes.status()).toBe(201);
    const negSession = await sessRes.json();

    // Submit 2 negotiation rounds so savings % & Recharts timeline populate
    const r1 = await request.post(`${API_BASE}/negotiations/${negSession.id}/offers`, {
      headers: apiHeaders,
      data: {
        actor: "COUNTERPARTY",
        terms: { unit_price: 340, payment_terms: "NET-15" },
        message_text: "Opening quote 340 USD",
        expected_version: negSession.version,
      },
    });
    expect(r1.status()).toBe(201);
    const v2 = (await r1.json()).session.version;

    const r2 = await request.post(`${API_BASE}/negotiations/${negSession.id}/offers`, {
      headers: apiHeaders,
      data: {
        actor: "COUNTERPARTY",
        terms: { unit_price: 306, payment_terms: "NET-30" },
        message_text: "Revised offer 306 USD Net-30",
        expected_version: v2,
      },
    });
    expect(r2.status()).toBe(201);

    // Visit Negotiation Workspace and verify all 4 Recharts visual sections render
    await page.goto(`/negotiations/${negSession.id}`);
    await expect(page.getByText("Q4 Industrial Valves Supply")).toBeVisible();
    await expect(page.getByRole("region", { name: /Pareto Frontier/i })).toBeVisible();
    await expect(page.getByRole("region", { name: /Concession Timeline/i })).toBeVisible();
    await expect(page.getByRole("region", { name: /Issue Utility Curve/i })).toBeVisible();
    await expect(page.getByRole("region", { name: /ZOPA & BATNA Band/i })).toBeVisible();

    // 3. Ingest supplier offer in conversation + trigger AI suggestion (creates PENDING approval)
    const convRes = await request.post(`${API_BASE}/conversations`, {
      headers: apiHeaders,
      data: {
        customer_id: customer.id,
        provider: "EMAIL",
        subject: "Valves Quotation",
        initial_message: "Product: Industrial Valves, quantity: 100 units, unit price: USD 306.00, payment terms NET-30.",
      },
    });
    expect(convRes.status()).toBe(201);
    const conv = await convRes.json();

    const sugRes = await request.post(`${API_BASE}/conversations/${conv.id}/ai-suggest`, {
      headers: apiHeaders,
      data: { approved_candidate: { proposed_terms: { unit_price: 295, payment_terms: "NET-45" } } },
    });
    expect(sugRes.status()).toBe(200);
    const sugBody = await sugRes.json();
    expect(sugBody.approval_request_id).toBeTruthy();

    // 4. Approve and send via Approval Center UI
    await page.goto("/approvals");
    await expect(page.getByRole("button", { name: /Approve/i }).first()).toBeVisible();
    await page.getByRole("button", { name: /Approve/i }).first().click();
    await expect(page.getByRole("alert")).toContainText(/approved/i);
    await page.getByLabel("Filter approvals by status").selectOption("APPROVED");
    await expect(page.getByText("SEND_AI_REPLY").first()).toBeVisible();

    // 5. Verify Real Persisted Analytics KPIs
    await page.goto("/analytics");
    await expect(page.getByTestId("kpi-savings")).toContainText("10.00%");
    await expect(page.getByTestId("kpi-ai-acceptance")).toContainText("100.0%");
    await expect(page.getByTestId("kpi-human-review")).toContainText("%");
  });

  test("Arabic RTL rendering across all 14 routes + axe-core zero critical violations + RTL screenshots", async ({
    page,
    request,
  }) => {
    // Log into seeded Arabic demo tenant if present, otherwise register fresh user
    let sessionId: string | null = null;
    await page.goto("/auth");

    // Audit /auth page with axe-core (zero critical violations)
    const authAxe = await new AxeBuilder({ page }).analyze();
    expect(authAxe.violations.filter((v) => v.impact === "critical")).toEqual([]);

    // Switch to Arabic RTL on AuthPage and verify dir="rtl"
    await page.getByTestId("auth-language-switcher").click();
    await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
    await expect(page.locator("html")).toHaveAttribute("lang", "ar");

    const loginAttempt = await request.post(`${API_BASE}/auth/login`, {
      data: { email: "demo@nukhba-procurement.sa", password: "DemoPass123!" },
    });

    if (loginAttempt.status() === 200) {
      const data = await loginAttempt.json();
      await page.getByRole("button", { name: /تسجيل الدخول/i }).click();
      await page.getByLabel(/البريد الإلكتروني/i).fill("demo@nukhba-procurement.sa");
      await page.getByLabel(/كلمة المرور/i).fill("DemoPass123!");
      await page.locator('form button[type="submit"]').click();
      await expect(page).toHaveURL(/\/$/);

      const dealsRes = await request.get(`${API_BASE}/deals`, {
        headers: {
          Authorization: `Bearer ${data.access_token}`,
          "X-Organization-Id": data.active_organization_id,
        },
      });
      const deals = await dealsRes.json();
      if (deals.items?.length > 0) {
        const sessRes = await request.get(`${API_BASE}/deals/${deals.items[0].id}/negotiations`, {
          headers: {
            Authorization: `Bearer ${data.access_token}`,
            "X-Organization-Id": data.active_organization_id,
          },
        });
        const sessions = await sessRes.json();
        sessionId = sessions[0]?.id || null;
      }
    } else {
      const uniq = `rtl-${Date.now()}`;
      await page.getByLabel(/اسم الشركة/i).fill("شركة الاختبار للتوريد");
      await page.getByLabel(/الاسم الكامل/i).fill("مستخدم تجريبي");
      await page.getByLabel(/البريد الإلكتروني للعمل/i).fill(`${uniq}@example.sa`);
      await page.getByLabel(/كلمة المرور/i).fill("Password123!");
      await page.locator('form button[type="submit"]').click();
      await expect(page).toHaveURL(/\/$/);
    }

    const routes = [
      "/",
      "/inbox",
      "/customers",
      "/leads",
      "/deals",
      "/approvals",
      "/knowledge",
      "/channels",
      "/analytics",
      "/team",
      "/settings",
      "/audit",
    ];
    if (sessionId) {
      routes.push(`/negotiations/${sessionId}`);
    }

    const auditedMainRoutes = new Set([
      "/",
      "/inbox",
      "/deals",
      "/approvals",
      "/analytics",
      ...(sessionId ? [`/negotiations/${sessionId}`] : []),
    ]);

    for (const route of routes) {
      await page.goto(route);
      await page.waitForLoadState("networkidle");
      await expect(page.locator("html")).toHaveAttribute("dir", "rtl");
      await expect(page.locator("main")).toBeVisible();

      if (auditedMainRoutes.has(route)) {
        const axeResult = await new AxeBuilder({ page }).analyze();
        const critical = axeResult.violations.filter((v) => v.impact === "critical");
        expect(critical, `Critical axe violations on ${route}: ${JSON.stringify(critical)}`).toEqual([]);
      }

      if (CAPTURE_SCREENSHOTS) {
        if (route === "/inbox") {
          // Click first conversation if visible so the threaded messages show in screenshot
          const firstConvBtn = page.locator("main button").first();
          if (await firstConvBtn.isVisible().catch(() => false)) {
            await firstConvBtn.click().catch(() => {});
            await page.waitForTimeout(400);
          }
          await page.screenshot({ path: path.join(ASSETS_DIR, "rtl-inbox.png"), fullPage: true });
        } else if (route === "/analytics") {
          await page.screenshot({ path: path.join(ASSETS_DIR, "rtl-analytics.png"), fullPage: true });
        } else if (sessionId && route === `/negotiations/${sessionId}`) {
          await page.waitForTimeout(500);
          await page.screenshot({
            path: path.join(ASSETS_DIR, "rtl-negotiation-workspace.png"),
            fullPage: true,
          });
        }
      }
    }
  });
});
