// Optional Playwright check of the landing page, /login and /register. The API is faked in the
// browser, so it creates no account. Needs the client running (MULA_TEST_URL).
import assert from "node:assert/strict";
const { chromium } = await import(process.env.MULA_PLAYWRIGHT_MODULE || "playwright");
const baseURL = process.env.MULA_TEST_URL || "http://localhost:3001";
const screenshots = process.env.MULA_SCREENSHOT_DIR || "/tmp";
const browser = await chromium.launch({ headless: true, executablePath: process.env.MULA_BROWSER_PATH });

// Relative luminance contrast of an element's text against the nearest opaque background.
async function contrastOf(locator) {
  return locator.evaluate((element) => {
    function rgb(value) {
      const numbers = value.match(/[\d.]+/g).map(Number);
      // color(srgb r g b / a) gives 0–1 channels; rgb() gives 0–255.
      if (value.startsWith("color(")) return { r: numbers[0] * 255, g: numbers[1] * 255, b: numbers[2] * 255, a: numbers[3] ?? 1 };
      return { r: numbers[0], g: numbers[1], b: numbers[2], a: numbers[3] ?? 1 };
    }
    function luminance({ r, g, b }) {
      const channel = (value) => { const s = value / 255; if (s <= 0.03928) return s / 12.92; return ((s + 0.055) / 1.055) ** 2.4; };
      return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b);
    }
    let node = element;
    let background = null;
    while (node) {
      const colour = rgb(getComputedStyle(node).backgroundColor);
      if (colour.a === 1) { background = colour; break; }
      node = node.parentElement;
    }
    background ??= rgb(getComputedStyle(document.body).backgroundColor);
    const style = getComputedStyle(element);
    const text = rgb(style.color);
    const opacity = Number(style.opacity);
    const alpha = text.a * opacity;
    const mixed = { r: text.r * alpha + background.r * (1 - alpha), g: text.g * alpha + background.g * (1 - alpha), b: text.b * alpha + background.b * (1 - alpha) };
    const [light, dark] = [luminance(mixed), luminance(background)].sort((a, b) => b - a);
    return (light + 0.05) / (dark + 0.05);
  });
}

async function fakeApi(page, { signedIn = false, relaxed = true } = {}) {
  const calls = [];
  await page.route("**/api/auth/**", async (route) => {
    const path = new URL(route.request().url()).pathname;
    const body = route.request().postDataJSON?.() ?? null;
    calls.push({ path, body });
    if (path === "/api/auth/rules") return route.fulfill({ json: { relaxed } });
    if (path === "/api/auth/me") {
      if (signedIn) return route.fulfill({ json: { id: "1", username: "owner", conversation_id: "c" } });
      return route.fulfill({ status: 401, json: { detail: "Please sign in." } });
    }
    if (path === "/api/auth/signup" && body.username === "taken") return route.fulfill({ status: 409, json: { detail: "That username is already taken." } });
    if (path === "/api/auth/signup") return route.fulfill({ status: 201, json: { id: "1", username: body.username, conversation_id: "c" } });
    if (path === "/api/auth/login") return route.fulfill({ status: 401, json: { detail: "Incorrect username or password." } });
    return route.fulfill({ status: 404, json: {} });
  });
  // The workspace itself isn't under test here; stop at its door.
  await page.route("**/workspace", (route) => route.fulfill({ contentType: "text/html", body: "<main><h1>Workspace reached</h1></main>" }));
  return calls;
}

async function noSideScroll(page) {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true, "no horizontal scroll");
}

try {
  for (const scheme of ["light", "dark"]) {
    const page = await browser.newPage({ viewport: { width: 1280, height: 900 }, colorScheme: scheme });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await fakeApi(page);
    await page.goto(baseURL + "/");
    // Black in both themes: the top bar with Download and Pricing, the headline and the centred sign-in card.
    await page.getByRole("heading", { level: 1, name: "Run what’s next" }).waitFor();
    assert.equal(await page.locator(".landing").evaluate((element) => getComputedStyle(element).backgroundColor), "rgb(0, 0, 0)");
    const nav = page.getByRole("navigation", { name: "Mula" });
    assert.equal(await nav.getByRole("link", { name: "Download" }).getAttribute("href"), "/download");
    const catalogueLink = nav.getByRole("link", { name: "Catalogue (opens in a new tab)" });
    assert.equal(await catalogueLink.getAttribute("href"), "/mula-catalogue");
    assert.equal(await catalogueLink.getAttribute("target"), "_blank");
    assert.equal(await catalogueLink.getAttribute("rel"), "noopener noreferrer");
    // Signed out: Log in at the top right, and no profile menu.
    assert.equal(await page.locator(".landing-nav-account").getByRole("link", { name: "Log in" }).getAttribute("href"), "/login");
    assert.equal(await page.locator(".profile-button").count(), 0);
    assert.equal(await nav.getByRole("link", { name: "Pricing" }).getAttribute("href"), "/pricing");
    assert.equal(await page.getByRole("link", { name: "Get started" }).getAttribute("href"), "/register");
    const card = page.locator(".landing-card");
    await card.getByLabel("Username").waitFor();
    await card.getByRole("button", { name: "Log in" }).waitFor();
    assert.equal(await nav.getByRole("link", { name: "About" }).count(), 0);
    // About sits below the sign-in card, out of the first screen.
    const about = page.getByRole("region", { name: "Software that small businesses can actually use." });
    assert.ok((await about.boundingBox()).y >= 900, "About starts below the fold");
    for (const name of ["Mula Workspace", "Mula Agents", "Mula Catalogue"]) await about.getByRole("heading", { level: 4, name }).waitFor();
    // The card sits in the middle of the page, with no visual beside it.
    const box = await card.boundingBox();
    assert.ok(Math.abs(box.x + box.width / 2 - 640) <= 2, `card centred, middle at ${box.x + box.width / 2}`);
    for (const locator of [page.locator(".landing-title"), nav.getByRole("link", { name: "Pricing" }), page.getByRole("link", { name: "Get started" }), card.getByRole("button", { name: "Log in" })]) {
      const ratio = await contrastOf(locator);
      assert.ok(ratio >= 4.5, `${scheme}: contrast ${ratio.toFixed(2)} for ${await locator.evaluate((element) => element.className)}`);
    }
    await page.screenshot({ path: `${screenshots}/landing-${scheme}.png`, fullPage: true });
    assert.deepEqual(errors, []);
    await page.close();
  }

  // Keyboard: the logo, Download, Pricing, Get started, then the card's username field.
  const keys = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const landingCalls = await fakeApi(keys);
  await keys.goto(baseURL + "/");
  // Wait for the account check, which adds Log in to the top bar.
  await keys.locator(".landing-nav-account").getByRole("link", { name: "Log in" }).waitFor();
  const focusOrder = [];
  for (let step = 0; step < 7; step += 1) {
    await keys.keyboard.press("Tab");
    focusOrder.push(await keys.evaluate(() => document.activeElement.getAttribute("aria-label") || document.activeElement.id || document.activeElement.textContent));
  }
  assert.deepEqual(focusOrder, ["Mula home", "Download", "Catalogue (opens in a new tab)", "Pricing", "Log in", "Get started", "username"]);

  // Logging in from the card uses the real login call and shows its error in place.
  await keys.getByLabel("Username").fill("owner");
  await keys.getByLabel("Password").fill("wrong-password-1");
  await keys.getByRole("button", { name: "Log in" }).click();
  await keys.getByRole("alert").filter({ hasText: "Incorrect username or password." }).waitFor();
  assert.deepEqual(landingCalls.filter((call) => call.path === "/api/auth/login").at(-1).body, { username: "owner", password: "wrong-password-1" });

  // Download: the same top bar with Download marked current, a button for the visitor's platform,
  // and every platform listed. No build exists yet, so no entry is a link.
  await keys.goto(baseURL + "/download");
  await keys.getByRole("heading", { level: 1, name: "Mula" }).waitFor();
  assert.equal(await keys.getByRole("navigation", { name: "Mula" }).getByRole("link", { name: "Download" }).getAttribute("aria-current"), "page");
  assert.equal(await keys.locator(".download-primary").getAttribute("href"), "#apps");
  assert.deepEqual(await keys.locator(".download-row dt").allTextContents(), ["iOS", "Android", "Windows", "macOS", "Linux"]);
  assert.equal(await keys.locator("a.download-option").count(), 0);

  // Catalogue: a public shop anyone can browse, a page of its own with no top bar: agents only for
  // now, without the built-in Operator.
  await keys.goto(baseURL + "/mula-catalogue");
  await keys.getByRole("heading", { level: 1, name: "Mula Catalogue" }).waitFor();
  // A page of its own: no top bar.
  assert.equal(await keys.locator(".landing-nav").count(), 0);
  assert.deepEqual(await keys.locator(".product-name").allTextContents(), ["Sales", "Customer service", "Video editor"]);
  assert.equal(await keys.getByRole("button", { name: "Apps" }).count(), 0);
  await keys.getByLabel("Search the catalogue").fill("captions");
  assert.deepEqual(await keys.locator(".product-name").allTextContents(), ["Video editor"]);
  await keys.getByLabel("Search the catalogue").fill("zzzz");
  await keys.getByText("Nothing matches that search.").waitFor();

  // A product page: readable signed out. Sales is a real agent, so a visitor is asked to log in to
  // add it. The old placeholder agents are gone. Apps and the Operator have no page.
  await keys.goto(baseURL + "/mula-catalogue/sales");
  await keys.getByRole("heading", { level: 1, name: "Sales" }).waitFor();
  assert.equal(await keys.locator(".landing-nav").count(), 0);
  assert.equal(await keys.getByRole("link", { name: "← All of the Catalogue" }).getAttribute("href"), "/mula-catalogue");
  // Logging in from here comes back to this page, to add the agent.
  assert.equal(await keys.getByRole("link", { name: "Log in to add" }).getAttribute("href"), "/login?next=%2Fmula-catalogue%2Fsales");
  for (const path of ["/mula-catalogue/store", "/mula-catalogue/marketing", "/mula-catalogue/operator", "/mula-catalogue/tokopedia-sync", "/mula-catalogue/not-a-real-entry"]) {
    const missing = await keys.goto(baseURL + path);
    assert.equal(missing.status(), 404, path);
  }

  // Pricing: a placeholder with three tiers; Personal is free and Team is 50k per person per month.
  await keys.goto(baseURL + "/pricing");
  await keys.getByRole("heading", { level: 1, name: "Pricing" }).waitFor();
  assert.equal(await keys.getByRole("navigation", { name: "Mula" }).getByRole("link", { name: "Pricing" }).getAttribute("aria-current"), "page");
  assert.deepEqual(await keys.locator(".pricing-card h2").allTextContents(), ["Personal", "Team", "Enterprise"]);
  assert.equal(await keys.getByRole("region", { name: "Personal" }).locator(".pricing-amount").textContent(), "Free");
  const team = keys.getByRole("region", { name: "Team" });
  assert.equal(await team.locator(".pricing-amount").textContent(), "50k");
  assert.equal(await team.locator(".pricing-period").textContent(), "per person / month");

  await keys.goto(baseURL + "/");
  await keys.getByRole("link", { name: "Get started" }).click();
  await keys.waitForURL("**/register");

  // Register, in development mode: any non-empty name and password, then straight to the workspace.
  const calls = await fakeApi(keys);
  await keys.getByRole("heading", { name: "Your beginning starts here" }).waitFor();
  await keys.getByText("Development mode: any username works.").waitFor();
  assert.equal(await keys.getByLabel("Password").getAttribute("minlength"), "1");
  await keys.getByLabel("Username").fill("taken");
  await keys.getByLabel("Password").fill("x");
  await keys.getByRole("button", { name: "Create account" }).click();
  await keys.getByRole("alert").filter({ hasText: "already taken" }).waitFor();
  await keys.getByLabel("Username").fill("A b");
  await keys.getByRole("button", { name: "Create account" }).click();
  // A new account opens at the assistant, where onboarding greets it.
  await keys.waitForURL("**/workspace#assistant");
  assert.deepEqual(calls.filter((call) => call.path === "/api/auth/signup").at(-1).body, { username: "A b", password: "x" });

  // Login with the real rules: the hints say so, and the switch is a link to /register.
  const strict = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await fakeApi(strict, { relaxed: false });
  await strict.goto(baseURL + "/login");
  await strict.getByText("At least 10 characters.").waitFor();
  assert.equal(await strict.getByLabel("Password").getAttribute("minlength"), "10");
  await strict.getByLabel("Username").fill("owner");
  await strict.getByLabel("Password").fill("wrong-password-1");
  await strict.getByRole("button", { name: "Log in" }).click();
  await strict.getByRole("alert").filter({ hasText: "Incorrect username or password." }).waitFor();
  assert.equal(await strict.getByRole("link", { name: "Create an account" }).getAttribute("href"), "/register");

  // Signed in already: /login goes straight to the workspace.
  const returning = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await fakeApi(returning, { signedIn: true });
  await returning.goto(baseURL + "/login");
  await returning.waitForURL("**/workspace");

  // Signed in: the landing page offers the workspace in place of the card, and the top bar shows a
  // profile menu (no Log in) with the workspace and Sign out.
  const member = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  await fakeApi(member, { signedIn: true });
  await member.goto(baseURL + "/");
  assert.equal(await member.getByRole("link", { name: "Go to workspace" }).getAttribute("href"), "/workspace");
  assert.equal(await member.locator(".landing-card").count(), 0);
  assert.equal(await member.locator(".landing-nav-account").getByRole("link", { name: "Log in" }).count(), 0);
  await member.getByRole("button", { name: "Account: owner" }).click();
  await member.getByText("Signed in as").waitFor();
  assert.equal(await member.locator(".profile-menu").getByRole("link", { name: "Open workspace" }).getAttribute("href"), "/workspace");
  await member.keyboard.press("Escape");
  assert.equal(await member.locator(".profile-menu").count(), 0);

  // Phone width: everything fits, nothing scrolls sideways.
  const phone = await browser.newPage({ viewport: { width: 375, height: 760 }, isMobile: true, hasTouch: true });
  await fakeApi(phone);
  for (const path of ["/", "/download", "/mula-catalogue", "/mula-catalogue/sales", "/pricing", "/login", "/register"]) {
    await phone.goto(baseURL + path);
    await phone.locator("h1").first().waitFor();
    await noSideScroll(phone);
  }
  await phone.goto(baseURL + "/");
  await phone.screenshot({ path: `${screenshots}/landing-phone.png`, fullPage: true });
  console.log("Landing browser check passed: top bar, centred sign-in card, contrast in both themes, keyboard order, login from the card, download, catalogue shop and product pages, pricing, signed-in landing and profile menu, register (relaxed rules, taken name, to the workspace), login (strict rules, error), signed-in shortcuts, phone width.");
} finally {
  await browser.close();
}
