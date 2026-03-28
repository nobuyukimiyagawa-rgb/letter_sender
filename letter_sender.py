import asyncio
import os
import json
import base64
import gspread
from oauth2client.service_account import ServiceAccountCredentials
from google import genai
from playwright.async_api import async_playwright

# ==========================================
# 設定（環境変数から取得）
# ==========================================
LOGIN_EMAIL = os.environ["LOGIN_EMAIL"]
LOGIN_PASS = os.environ["LOGIN_PASS"]
PROJECT_ID = "12774"

FAVORITE_URL = "https://common-bank.com/companies/favorite?uid=14358&sort=4#search_result"
PROJECT_MEMO_URL = f"https://common-bank.com/companies/project/consult/{PROJECT_ID}"

GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
client = genai.Client(api_key=GEMINI_API_KEY)
MODEL_NAME = "gemini-2.5-flash"

# スプレッドシート設定
CREDENTIALS_FILE = "/tmp/google_credentials.json"
SPREADSHEET_URL = "https://docs.google.com/spreadsheets/d/1ymnLnqThjx8H4APOWvmvXlAjlcY3sSbpUYH0UnuiRjE/edit?usp=sharing"

# ステータス列（A列 = 1）
STATUS_COLUMN_NUMBER = 1
STATUS_TEXT = "スカウト送信（3月）"

# 処理人数
MAX_PROCESS_COUNT = 20
# ==========================================


def setup_google_credentials():
    """GOOGLE_CREDENTIALS_BASE64 環境変数からJSONファイルを復元"""
    creds_b64 = os.environ["GOOGLE_CREDENTIALS_BASE64"]
    creds_json = base64.b64decode(creds_b64).decode("utf-8")
    with open(CREDENTIALS_FILE, "w") as f:
        f.write(creds_json)
    print(f"✅ Google認証ファイルを復元しました: {CREDENTIALS_FILE}")


async def generate_letter_with_gemini(advisor_profile, advisor_name):
    print(f"      ✨ Gemini 2.5 Flash が「{advisor_name}様」へのレターを執筆中...")

    nexgate_info = (
        "【自社：株式会社ネクスゲート】\n"
        "ビジョン：ものづくりに集中できる、建設業界へ。\n"
        "課題認識：建設業界に必要なのは、大げさな改革ではなく、現場の課題を一つずつ解決し、事業を前に進める「実動力」です。\n"
        "事業内容：外部の助言者ではなく、経営の当事者としてプロジェクトをリードする、建設業特化の伴走型経営支援。"
    )

    prompt = (
        f"あなたは株式会社ネクスゲートの採用担当者です。\n"
        f"以下の【顧問プロフィール】を分析し、今の建設業界に「{advisor_name}様」の知見が必要な理由を伝える「30分面談の打診レター」を作成してください。\n"
        f"\n"
        f"【構成と条件】\n"
        f"1. **呼称**: 必ず**「{advisor_name}様」**を使用すること。「貴殿」や「顧問様」は不可。\n"
        f"2. **書き出し**: 名乗りは不要。「突然のご連絡失礼いたします。」から開始。\n"
        f"3. **実績の引用**: プロフィール内の**具体的な社名・数字・プロジェクト**を引用し、「{advisor_name}様が〇〇で積み重ねてこられた実績」への敬意を示してください。\n"
        f"4. **【重要】親和性の提示**:\n"
        f"   - 「変革」や「革命」といった大げさな言葉は避けてください。\n"
        f"   - 代わりに、「建設業界が抱える実務的な課題を解決するためには、{advisor_name}様が〇〇で培われた『確かな推進力』や『組織運営の知見』をお借りしたいのです」といった、**堅実かつ実務的な文脈**にしてください。\n"
        f"   - 「その貴重なご経験を、ぜひ建設業界というフィールドで活かしていただけないでしょうか」というオファーにする。\n"
        f"5. **NGワード**:\n"
        f"   - 「外部」「部外者」（距離感があるため禁止）\n"
        f"   - 「泥にまみれて」（不適切）\n"
        f"   - 「変革」「革命」「劇的」（大げさすぎるため禁止）\n"
        f"   - 「〇〇様その人です」（強すぎるため禁止）\n"
        f"6. **結び**: ご挨拶を兼ねて、オンラインで30分ほどお話ししたいと打診。\n"
        f"7. **文体**: 礼儀正しく、落ち着いた大人のビジネス調。\n"
        f"8. **文字数**: 400字〜600字程度。件名不要。本文のみ。\n"
        f"\n"
        f"【自社情報】\n{nexgate_info}\n"
        f"\n"
        f"【顧問プロフィール】\n{advisor_profile}\n"
    )

    max_retries = 3
    for attempt in range(max_retries):
        try:
            response = client.models.generate_content(model=MODEL_NAME, contents=prompt)
            return response.text
        except Exception as e:
            error_msg = str(e)
            if "429" in error_msg or "RESOURCE_EXHAUSTED" in error_msg:
                wait_time = 70
                print(f"      ⏳ API制限検知。{wait_time}秒待機して再試行します... ({attempt+1}/{max_retries})")
                await asyncio.sleep(wait_time)
            else:
                print(f"      ❌ Gemini生成エラー: {e}")
                return None
    return None


def update_google_sheet(advisor_id, advisor_name):
    """IDを必ず6桁0埋めにして検索"""
    if not os.path.exists(CREDENTIALS_FILE):
        print(f"      ⚠️ JSONキーファイルが見つかりません: {CREDENTIALS_FILE}")
        return

    try:
        scope = ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive']
        creds = ServiceAccountCredentials.from_json_keyfile_name(CREDENTIALS_FILE, scope)
        gc = gspread.authorize(creds)

        sh = gc.open_by_url(SPREADSHEET_URL)
        worksheet = sh.sheet1

        formatted_id = str(advisor_id).zfill(6)
        print(f"      🔍 シート内で顧問ID「{formatted_id}」を検索中...")

        cell = worksheet.find(formatted_id)

        if cell:
            print(f"      📝 ID:{formatted_id} を発見 (行: {cell.row})。A列更新...")
            worksheet.update_cell(cell.row, STATUS_COLUMN_NUMBER, STATUS_TEXT)
            print(f"      📊 シート更新成功！")
        else:
            print(f"      ⚠️ ID「{formatted_id}」が見つかりませんでした。")

    except Exception as e:
        print(f"      ❌ シート更新エラー: {e}")


async def main():
    print(f"\n🚀 【Gemini 2.5 Flash版】{MAX_PROCESS_COUNT}名自動処理を開始します...")

    # Google認証ファイル復元
    setup_google_credentials()

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()

        # 1. ログイン
        print("🌍 ログイン中...")
        await page.goto("https://common-bank.com/companies/sign_in")
        await page.fill('#UserLoginId', LOGIN_EMAIL)
        await page.fill('#UserPassword', LOGIN_PASS)
        await page.click('#loginButton')
        await page.wait_for_load_state("networkidle")
        print("✅ ログイン完了")

        processed_count = 0

        while processed_count < MAX_PROCESS_COUNT:
            print(f"\n========== [{processed_count + 1}/{MAX_PROCESS_COUNT}] 人目 ==========")

            # お気に入りページへ
            await page.goto(FAVORITE_URL, wait_until="load")
            await page.wait_for_timeout(2000)

            advisor_card = page.locator('.advisor-info.modal-advisor').first
            if await advisor_card.count() == 0:
                print("🏁 リストが空になりました。終了します。")
                break

            # 名前クリーニング
            advisor_text = await advisor_card.inner_text()
            raw_line = advisor_text.split("\n")[0].strip()
            if "顧問" in raw_line:
                advisor_name = raw_line.split("顧問")[0].strip()
            else:
                advisor_name = raw_line.split(" ")[0].strip()

            aid = await advisor_card.get_attribute("data-aid")
            print(f"🎯 ターゲット: {advisor_name} (ID: {aid})")

            # --- A. プロフィール取得 ---
            await advisor_card.click()
            modal_selector = '#modal_advisor .carousel-item.active'
            await page.wait_for_selector(f'{modal_selector} .modal-body', state="visible")
            profile_text = await page.locator(f'{modal_selector} .modal-body').inner_text()
            await page.locator(f'{modal_selector} button.close').click()
            await page.wait_for_timeout(1000)

            # --- B. AIレター生成 ---
            letter = await generate_letter_with_gemini(profile_text, advisor_name)
            if not letter:
                print("⚠️ 生成失敗のためスキップ")
                processed_count += 1
                continue

            # --- C. 相談画面へ遷移 ---
            checkbox = page.locator(f'span.consult-advisor[data-aid="{aid}"]').first
            if await checkbox.get_attribute("data-status") != "true":
                await checkbox.click(force=True)
                await page.wait_for_timeout(3000)

            async with page.expect_navigation(wait_until="networkidle"):
                await page.click("#consult_advisor")

            if await page.locator("#ConsultProjectId").count() == 0:
                await page.reload(wait_until="networkidle")

            # --- D. 入力＆自動送信 ---
            print("📝 レターを入力中...")
            await page.select_option("#ConsultProjectId", value=PROJECT_ID)
            await page.fill("#ConsultMessage", letter)

            print("🚀 送信します...")
            submit_btn = page.locator('input[type="submit"], button:has-text("相談する")').first
            async with page.expect_navigation(wait_until="networkidle"):
                await submit_btn.click()
            print("✅ 送信完了！")

            # --- E. メモ記入 ---
            print("📝 メモ記入のため案件管理画面へ...")
            await page.goto(PROJECT_MEMO_URL, wait_until="load")
            try:
                memo_div = page.locator(f'div.tag_memo:has(input[data-aid="{aid}"])').first
                if await memo_div.count() > 0:
                    print("      👉 メモ欄をクリック...")
                    await memo_div.click()
                    await page.wait_for_timeout(1000)

                    print("      ✏️ 「スカウト済み」と記入...")
                    target_input = page.locator(f'input.memo_text[data-aid="{aid}"]').first
                    await target_input.fill("スカウト済み")

                    target_save = page.locator(f'input.memo_save[data-target_no="{aid}"]').first
                    await target_save.click()
                    print("      ✅ 保存完了")
                    await page.wait_for_timeout(1000)
                else:
                    print(f"      ⚠️ メモ欄が見つかりません。")
            except Exception as e:
                print(f"      ❌ メモ記入エラー: {e}")

            # --- F. スプレッドシート更新 ---
            print("📊 スプレッドシートを更新します...")
            update_google_sheet(aid, advisor_name)

            # --- G. リストから削除 & リロード ---
            print("🧹 リストから削除して、次の人を先頭にします...")
            await page.goto(FAVORITE_URL, wait_until="load")

            c_box = page.locator(f'span.consult-advisor[data-aid="{aid}"]').first
            if await c_box.get_attribute("data-status") == "true":
                await c_box.click(force=True)
                await page.wait_for_timeout(500)

            f_box = page.locator(f'span.favorite-advisor[data-aid="{aid}"]').first
            if await f_box.get_attribute("data-status") == "true":
                await f_box.click(force=True)
                await page.wait_for_timeout(2000)

            print("🔄 ページをリロードしています...")
            await page.reload(wait_until="load")
            await page.wait_for_timeout(2000)

            print(f"✨ {advisor_name} さんの処理完了。")
            processed_count += 1

            # API制限対策
            if processed_count < MAX_PROCESS_COUNT:
                print("\n☕️ 次の処理準備のため、5秒待機します...")
                await asyncio.sleep(5)

        print(f"\n🎉 {MAX_PROCESS_COUNT}名分の処理が完了しました！")
        await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
