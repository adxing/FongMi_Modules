import json
import os
import urllib.request
import subprocess
import hashlib

# --- 配置区 ---
SOURCE_URL = "https://github.com/FongMi/Release/releases/download/module/catalog.json"
MODULS_DIR = "moduls"
LOCAL_CATALOG = "catalog.json"

# 你的 GitHub 信息
GITHUB_USER = "adx"
GITHUB_REPO = "FongMi"

# GitHub Actions 环境变量
KEYSTORE_PASS = os.environ.get('KEYSTORE_PASSWORD')
KEY_ALIAS = os.environ.get('KEY_ALIAS')
KEY_PASS = os.environ.get('KEY_PASSWORD')
APKSIGNER = os.environ.get('APKSIGNER')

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

def main():
    if not os.path.exists(MODULS_DIR):
        os.makedirs(MODULS_DIR)

    # 1. 下载最新 catalog.json
    temp_json = "temp_catalog.json"
    if not download_file(SOURCE_URL, temp_json):
        return
        
    with open(temp_json, 'r', encoding='utf-8') as f:
        data = json.load(f)

    # 2. 遍历 artifacts 处理 APK
    for module in data.get("modules", []):
        for artifact in module.get("artifacts", []):
            remote_url = artifact.get("url", "")
            remote_sha = artifact.get("sha256", "")
            
            # 获取文件名 (例如 runtime-python-1.1.4-arm64-v8a.apk)
            filename = remote_url.split("/")[-1]
            local_path = os.path.join(MODULS_DIR, filename)
            
            # 检查本地是否存在，以及 SHA256 是否一致
            local_sha = get_sha256(local_path)
            if local_sha == remote_sha:
                print(f"✅ [{filename}] 本地已是最新，跳过。")
                continue
                
            print(f"🔄 [{filename}] 发现更新，开始下载处理...")
            temp_apk = f"temp_{filename}"
            if not download_file(remote_url, temp_apk):
                continue
                
            # 重新签名
            signed_apk = f"signed_{filename}"
            cmd = [
                APKSIGNER, "sign",
                "--ks", "my-release.jks",
                "--ks-key-alias", KEY_ALIAS,
                "--ks-pass", f"pass:{KEYSTORE_PASS}",
                "--key-pass", f"pass:{KEY_PASS}",
                "--out", signed_apk,
                temp_apk
            ]
            try:
                subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
                print(f"  签名成功。")
            except subprocess.CalledProcessError:
                print(f"❌ 签名失败，请检查签名文件和密码！")
                os.remove(temp_apk)
                continue
                
            # 覆盖本地原文件
            os.replace(signed_apk, local_path)
            os.remove(temp_apk)
            
            # 更新 JSON 中的信息
            # 修改 URL 指向你自己的仓库 raw 链接
            artifact["url"] = f"https://raw.githubusercontent.com/{GITHUB_USER}/{GITHUB_REPO}/main/{MODULS_DIR}/{filename}"
            # 重新计算签名后的文件大小和 SHA256
            artifact["size"] = os.path.getsize(local_path)
            artifact["sha256"] = get_sha256(local_path)
            
    # 3. 保存修改后的 catalog.json
    with open(LOCAL_CATALOG, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        
    print(f"🎉 全部完成！已生成新的 {LOCAL_CATALOG}")
    os.remove(temp_json)

if __name__ == "__main__":
    main()
