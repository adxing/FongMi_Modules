import json
import os
import urllib.request
import urllib.error
import subprocess
import hashlib
import shutil

# --- 配置区 ---
SOURCE_URL = "https://github.com/FongMi/Release/releases/download/module/catalog.json"
GITHUB_USER = "adxing"
GITHUB_REPO = "FongMi_Modules"
RELEASE_TAG = "Modules"

LOCAL_SOURCE_JSON = os.path.join("moduls", "source_catalog.json")
LOCAL_SIGNED_JSON = os.path.join("moduls", "signed_catalog.json")

KEYSTORE_PASS = os.environ.get('KEYSTORE_PASSWORD')
KEY_ALIAS = os.environ.get('KEY_ALIAS')
KEY_PASS = os.environ.get('KEY_PASSWORD')
APKSIGNER = os.environ.get('APKSIGNER')
GITHUB_TOKEN = os.environ.get('GITHUB_TOKEN')

RELEASE_API_URL = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/tags/{RELEASE_TAG}"


def download_file(url, path):
    print(f"⬇️ 下载: {url}")
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response, open(path, 'wb') as out_file:
            out_file.write(response.read())
        return True
    except Exception as e:
        print(f"❌ 下载失败: {e}")
        return False


def get_sha256(path):
    if not os.path.exists(path):
        return None
    sha256_hash = hashlib.sha256()
    with open(path, "rb") as f:
        for byte_block in iter(lambda: f.read(4096), b""):
            sha256_hash.update(byte_block)
    return sha256_hash.hexdigest()


def delete_local_old_apks(keep_filenames):
    """删除本地 outputs 目录中不在白名单里的 APK。"""
    print("\n🧹 开始清理本地旧版本 APK...")
    removed = 0
    for existing_file in os.listdir("outputs"):
        if not existing_file.lower().endswith(".apk"):
            continue
        if existing_file not in keep_filenames:
            old_path = os.path.join("outputs", existing_file)
            try:
                os.remove(old_path)
                print(f"🗑️ 已删除本地旧 APK: {existing_file}")
                removed += 1
            except Exception as e:
                print(f"❌ 删除本地 {existing_file} 失败: {e}")
    if removed == 0:
        print("   本地没有需要清理的旧 APK。")


def delete_remote_old_apks(keep_filenames):
    """删除 GitHub Release 中不在白名单里的 APK。"""
    print("\n🧹 开始清理 GitHub Release 上的旧版本 APK...")
    if not GITHUB_TOKEN:
        print("⚠️ 未设置 GITHUB_TOKEN，跳过远程清理。")
        return

    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "cleanup-script"
    }

    # 第一步：通过 tag 获取 release 的 id
    tag_url = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/tags/{RELEASE_TAG}"
    try:
        req = urllib.request.Request(tag_url, headers=headers)
        with urllib.request.urlopen(req) as resp:
            release_data = json.loads(resp.read().decode('utf-8'))
        release_id = release_data["id"]
        print(f"   Release ID: {release_id}")
    except urllib.error.HTTPError as e:
        print(f"❌ 获取 Release ID 失败: {e.code} {e.reason}")
        return

    # 第二步：用 release id 获取真实的资产列表（分页）
    assets_url = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/{release_id}/assets"
    all_assets = []
    page = 1
    while True:
        try:
            req = urllib.request.Request(f"{assets_url}?per_page=100&page={page}", headers=headers)
            with urllib.request.urlopen(req) as resp:
                page_assets = json.loads(resp.read().decode('utf-8'))
            if not page_assets:
                break
            all_assets.extend(page_assets)
            page += 1
        except urllib.error.HTTPError as e:
            print(f"❌ 获取资产列表失败: {e.code} {e.reason}")
            return

    print(f"   实际资产数量: {len(all_assets)}")
    print(f"   资产名: {[a.get('name') for a in all_assets]}")

    # 第三步：删除不在白名单里的 APK
    removed = 0
    for asset in all_assets:
        name = asset.get("name", "")
        if name in keep_filenames:
            print(f"   ✅ 保留: {name}")
            continue
        if not name.lower().endswith(".apk"):
            continue
        asset_id = asset["id"]
        delete_url = f"https://api.github.com/repos/{GITHUB_USER}/{GITHUB_REPO}/releases/assets/{asset_id}"
        try:
            del_req = urllib.request.Request(delete_url, headers=headers, method="DELETE")
            with urllib.request.urlopen(del_req) as r:
                print(f"🗑️ 已删除: {name}")
                removed += 1
        except urllib.error.HTTPError as e:
            body = e.read().decode('utf-8', errors='ignore')
            print(f"❌ 删除 {name} 失败: {e.code} {e.reason} | {body}")

    print(f"🧹 清理完成，共删除 {removed} 个旧 APK。")


def main():
    if not os.path.exists("outputs"):
        os.makedirs("outputs")
    if not os.path.exists("moduls"):
        os.makedirs("moduls")

    # 1. 下载最新原版 JSON
    if not download_file(SOURCE_URL, "temp_new_source.json"):
        print("❌ 无法获取源 catalog.json，停止运行。")
        exit(1)

    with open("temp_new_source.json", 'r', encoding='utf-8') as f:
        new_source_data = json.load(f)

    # 2. 加载本地状态记录
    old_source_data = {}
    old_signed_data = {}
    is_first_run = not os.path.exists(LOCAL_SOURCE_JSON)

    if os.path.exists(LOCAL_SOURCE_JSON):
        with open(LOCAL_SOURCE_JSON, 'r', encoding='utf-8') as f:
            old_json = json.load(f)
            for mod in old_json.get("modules", []):
                for art in mod.get("artifacts", []):
                    filename = art.get("url", "").split("/")[-1]
                    if filename:
                        old_source_data[filename] = art.get("sha256", "")

    if os.path.exists(LOCAL_SIGNED_JSON):
        with open(LOCAL_SIGNED_JSON, 'r', encoding='utf-8') as f:
            signed_json = json.load(f)
            for mod in signed_json.get("modules", []):
                for art in mod.get("artifacts", []):
                    filename = art.get("url", "").split("/")[-1]
                    if filename:
                        old_signed_data[filename] = art

    # 3. 遍历处理新 JSON
    new_filenames = set()  # 新 JSON 中所有文件名 = 白名单
    for module in new_source_data.get("modules", []):
        for artifact in module.get("artifacts", []):
            remote_url = artifact.get("url", "")
            new_sha256 = artifact.get("sha256", "")
            filename = remote_url.split("/")[-1]
            new_filenames.add(filename)
            local_apk_path = os.path.join("outputs", filename)

            need_download = False
            if is_first_run:
                need_download = True
            elif filename not in old_source_data:
                need_download = True
            elif old_source_data[filename] != new_sha256:
                need_download = True

            if need_download:
                print(f"🔄 [{filename}] 发现更新，开始下载并签名...")
                temp_apk = f"temp_{filename}"
                if not download_file(remote_url, temp_apk):
                    continue

                cmd = [
                    APKSIGNER, "sign",
                    "--ks", "my-release.jks",
                    "--ks-key-alias", KEY_ALIAS,
                    "--ks-pass", f"pass:{KEYSTORE_PASS}",
                    "--key-pass", f"pass:{KEY_PASS}",
                    "--v4-signing-enabled", "false",
                    "--out", local_apk_path,
                    temp_apk
                ]
                try:
                    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
                    print(f"  签名成功。")
                except subprocess.CalledProcessError:
                    print(f"❌ 签名失败！")
                    os.remove(temp_apk)
                    continue

                os.remove(temp_apk)

                artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
                artifact["size"] = os.path.getsize(local_apk_path)
                artifact["sha256"] = get_sha256(local_apk_path)
            else:
                print(f"✅ [{filename}] 未更新，跳过下载。")
                artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
                if filename in old_signed_data:
                    artifact["size"] = old_signed_data[filename].get("size")
                    artifact["sha256"] = old_signed_data[filename].get("sha256")
                else:
                    print(f"⚠️ 警告：虽然原版未变，但缺少上次的签名记录，可能导致校验失败！")

    # 4. 本地清理旧 APK（白名单驱动）
    delete_local_old_apks(new_filenames)

    # 5. 保存最终输出
    with open(os.path.join("outputs", "catalog.json"), 'w', encoding='utf-8') as f:
        json.dump(new_source_data, f, ensure_ascii=False, indent=2)

    # 6. 更新本地基准文件
    shutil.copy("temp_new_source.json", LOCAL_SOURCE_JSON)
    shutil.copy(os.path.join("outputs", "catalog.json"), LOCAL_SIGNED_JSON)
    print(f"✅ 已更新本地状态文件: {LOCAL_SOURCE_JSON} 和 {LOCAL_SIGNED_JSON}")

    # 7. 远程清理 GitHub Release 旧 APK（白名单驱动）
    delete_remote_old_apks(new_filenames)


if __name__ == "__main__":
    main()
