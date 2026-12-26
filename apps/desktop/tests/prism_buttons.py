"""Exercise Prism navigation in a disposable profile. List unverified controls separately."""
import json
import re
from playwright.sync_api import expect


def audit(page, browser, root, errors):
    output = root / "apps/desktop/src-tauri/target/prism-buttons.json"
    page.evaluate("localStorage.setItem('kiln.setup.v4','done')")
    page.reload()
    page.set_default_timeout(2000)
    page.set_default_navigation_timeout(15000)
    results = []
    def enter(i):
        page.evaluate("i=>location.hash='p'+i", i)
        page.locator(f"#prism[data-page='{i}'] section#p{i}").wait_for()

    def verify(action, button):
        destination = re.fullmatch(r"go\((\d+)\)", action)
        html = page.locator("html")
        fold = page.locator("header .fold")
        before = html.get_attribute("data-motion")
        expanded = fold.get_attribute("aria-expanded")
        button.click()
        if destination or action == "profile()":
            target = destination[1] if destination else "49"
            page.locator(f"#prism[data-page='{target}'] section#p{target}").wait_for()
        elif action == "menu()":
            page.get_by_role("dialog").first.wait_for()
            page.keyboard.press("Escape")
            page.get_by_role("dialog").first.wait_for(state="hidden")
        elif action == "fold()":
            expect(fold).not_to_have_attribute("aria-expanded", expanded)
            fold.click()
            expect(fold).to_have_attribute("aria-expanded", expanded)
        elif action in ("motionSwitch()", "headerMotion"):
            assert html.get_attribute("data-motion") != before
            button.click()
        elif action.startswith("theme("):
            expect(html).to_have_attribute("data-theme", ["Prism","Lagoon","Sunset"][int(action[6])])
        elif action == "copyStyle()":
            expect(button).to_have_text("CSS disalin")
        elif action in ("inspectChat()", "inspect"):
            panel = page.get_by_label("Runtime inspector", exact=True)
            panel.wait_for()
            panel.get_by_text("Tutup", exact=True).click()
            panel.wait_for(state="hidden")
        else:
            raise ValueError(action)

    for i in range(65):
        enter(i)
        page.wait_for_timeout(150)
        controls = page.locator("button:visible")
        items = controls.evaluate_all("""bs=>bs.map(b=>[
            b.getAttribute('aria-label')||b.title||b.innerText.slice(0,80),
            b.dataset.action||(b.matches('header .motion')?'headerMotion':b.matches('footer button')?'inspect':''),
            b.disabled])""")
        for index,(name,action,disabled) in enumerate(items):
            status = "disabled" if disabled else "pending"
            if action and not disabled:
                try:
                    enter(i)
                    selector = ("header .motion" if action=="headerMotion"
                                else "footer button" if action=="inspect" else f'button[data-action="{action}"]:visible')
                    nth = sum(1 for x in items[:index] if x[1]==action)
                    verify(action,page.locator(selector).nth(nth))
                    status = "pass"
                except Exception as e:
                    status = "failed: "+str(e)[:240]
                    page.keyboard.press("Escape")
                    print(i,index,action,ascii(status),flush=True)
                    if page.get_by_role("dialog").count():
                        page.reload()
            results.append(dict(page=i,index=index,label=name,action=action,status=status))
        output.write_text(json.dumps(dict(buttons=results,errors=errors),ensure_ascii=False,indent=1),encoding="utf8")
    from collections import Counter
    print(Counter(r["status"].split(":")[0] for r in results))
    assert not errors and not any(r["status"].startswith("failed") for r in results)

