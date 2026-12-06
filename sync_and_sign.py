import json
import os
import urllib.request
import subprocess
import hashlib

# --- 配置区 ---
SOURCE_URL = "https://github.com/FongMi/Release/releases/download/module/catalog.json"
OUTPUT_DIR = "outputs" # 存放准备上传到 Release 的文件

# 你的 GitHub 信息（已修正）
GITHUB_USER = "adxing"
GITHUB_REPO = "FongMi_Modules"
RELEASE_TAG = "Modules" # 你想要的 Release 标签名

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
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)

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
            
            # 获取文件名
            filename = remote_url.split("/")[-1]
            local_path = os.path.join(OUTPUT_DIR, filename)
            
            # 下载 APK
            print(f"🔄 [{filename}] 开始下载处理...")
            temp_apk = f"temp_{filename}"
            if not download_file(remote_url, temp_apk):
                continue
                
            # 重新签名
            signed_apk = os.path.join(OUTPUT_DIR, filename)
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
                
            os.remove(temp_apk)
            
            # 更新 JSON 中的信息
            # 修改 URL 指向你正确的 Release 链接
            artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
            # 重新计算签名后的文件大小和 SHA256
            artifact["size"] = os.path.getsize(signed_apk)
            artifact["sha256"] = get_sha256(signed_apk)
            
    # 3. 保存修改后的 catalog.json 到输出目录
    final_json_path = os.path.join(OUTPUT_DIR, "catalog.json")
    with open(final_json_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        
    print(f"🎉 全部完成！文件已准备好发布到 Release。")
    os.remove(temp_json)

if __name__ == "__main__":
    main()
