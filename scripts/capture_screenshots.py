import time
from pathlib import Path
from playwright.sync_api import sync_playwright

def capture_all():
    output_dir = Path("docs/images")
    output_dir.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": 1366, "height": 800},
            device_scale_factor=1.5,
            color_scheme="light"
        )
        page = context.new_page()

        def goto_home():
            page.goto("http://localhost:1420/")
            page.wait_for_load_state("networkidle")
            time.sleep(1)

        # 1. 01_dashboard.png
        print("[*] 1. Capturing 01_dashboard.png")
        goto_home()
        page.screenshot(path=str(output_dir / "01_dashboard.png"))

        # 2. 02_create_project_modal.png
        print("[*] 2. Capturing 02_create_project_modal.png")
        goto_home()
        page.locator("button:has-text('新建采集项目')").first.click()
        time.sleep(0.6)
        page.screenshot(path=str(output_dir / "02_create_project_modal.png"))

        # 3. 02_crawl_wizard.png
        print("[*] 3. Capturing 02_crawl_wizard.png")
        goto_home()
        page.locator("button:has-text('发起采集')").first.click()
        time.sleep(0.6)
        sample_btn = page.locator("button:has-text('填入测试示例')")
        if sample_btn.count() > 0:
            sample_btn.click()
            time.sleep(0.4)
        page.screenshot(path=str(output_dir / "02_crawl_wizard.png"))

        # 4. 03_crawls_monitor.png
        print("[*] 4. Capturing 03_crawls_monitor.png")
        goto_home()
        page.locator("button:has-text('采集监控')").click()
        time.sleep(0.8)
        page.screenshot(path=str(output_dir / "03_crawls_monitor.png"))

        # 5. 04_documents_archive.png
        print("[*] 5. Capturing 04_documents_archive.png")
        goto_home()
        page.locator("button:has-text('文档归档')").click()
        time.sleep(0.8)
        page.screenshot(path=str(output_dir / "04_documents_archive.png"))

        # 6. 05_plugins.png
        print("[*] 6. Capturing 05_plugins.png")
        goto_home()
        page.locator("button:has-text('规则与插件')").click()
        time.sleep(0.8)
        page.screenshot(path=str(output_dir / "05_plugins.png"))

        # 7. 06_research_agent.png
        print("[*] 7. Capturing 06_research_agent.png")
        goto_home()
        page.locator("button:has-text('定向调研')").click()
        time.sleep(0.8)
        page.screenshot(path=str(output_dir / "06_research_agent.png"))

        # 8. 07_workflow_guide.png
        print("[*] 8. Capturing 07_workflow_guide.png")
        goto_home()
        page.locator("button:has-text('使用教程')").first.click()
        time.sleep(0.8)
        page.screenshot(path=str(output_dir / "07_workflow_guide.png"))

        # 9. 08_settings.png
        print("[*] 9. Capturing 08_settings.png")
        goto_home()
        page.locator("button:has-text('系统设置')").click()
        time.sleep(0.8)
        page.screenshot(path=str(output_dir / "08_settings.png"))

        browser.close()
        print("[+] All 9 screenshots generated successfully!")

if __name__ == "__main__":
    capture_all()
