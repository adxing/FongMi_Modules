import json
import os
import urllib.request
import subprocess
import hashlib

# --- 配置区 ---
SOURCE_URL = "https://github.com/FongMi/Release/releases/download/module/catalog.json"

GITHUB_USER = "adxing"
GITHUB_REPO = "FongMi_Modules"
RELEASE_TAG = "Modules"
MY_CATALOG_URL = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/catalog.json"

KEYSTORE_PASS = os.environ.get('KEYSTORE_PASSWORD')
KEY_ALIAS = os.environ.get('KEY_ALIAS')
KEY_PASS = os.environ.get('KEY_PASSWORD')
APKSIGNER = os.environ.get('APKSIGNER')

def download_json(url, path):
    print(f"⬇️ 尝试下载: {url}")
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response, open(path, 'wb') as out_file:
            out_file.write(response.read())
        return True
    except Exception as e:
        print(f"  (未找到或下载失败，忽略)")
        return False

def download_file(url, path):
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
    if not os.path.exists("outputs"):
        os.makedirs("outputs")

    # 1. 下载原版最新 JSON
    if not download_json(SOURCE_URL, "source_catalog.json"):
        print("❌ 无法获取源 catalog.json，停止运行。")
        return
        
    with open("source_catalog.json", 'r', encoding='utf-8') as f:
        source_data = json.load(f)

    # 2. 尝试下载你上次上传的旧 JSON（作为比对基准）
    my_data = {}
    if download_json(MY_CATALOG_URL, "my_catalog.json"):
        with open("my_catalog.json", 'r', encoding='utf-8') as f:
            my_data_raw = json.load(f)
            # 建立索引：{ "文件名": {"sha256": "...", "size": ...} }
            for mod in my_data_raw.get("modules", []):
                for art in mod.get("artifacts", []):
                    filename = art.get("url", "").split("/")[-1]
                    if filename:
                        my_data[filename] = art

    # 3. 遍历对比并处理
    for module in source_data.get("modules", []):
        for artifact in module.get("artifacts", []):
            remote_url = artifact.get("url", "")
            source_sha = artifact.get("sha256", "")
            
            filename = remote_url.split("/")[-1]
            local_path = os.path.join("outputs", filename)
            
            # 【核心比对逻辑】
            # 如果该文件在你的旧 JSON 里存在，且它的原版 SHA256 和现在原版一致
            # 说明原版文件没变，可以直接复用你上次签名后的数据！
            if filename in my_data and my_data[filename].get("original_sha") == source_sha:
                print(f"✅ [{filename}] 原版未更新，复用历史签名记录。")
                artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
                artifact["size"] = my_data[filename].get("size")
                artifact["sha256"] = my_data[filename].get("sha256")
                continue
                
            print(f"🔄 [{filename}] 发现新版本，开始下载和签名...")
            temp_apk = f"temp_{filename}"
            if not download_file(remote_url, temp_apk):
                continue
                
            # 签名
            signed_apk = os.path.join("outputs", filename)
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
            
            # 记录签名后的真实数据
            artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
            artifact["size"] = os.path.getsize(signed_apk)
            artifact["sha256"] = get_sha256(signed_apk)
            
            # 在 JSON 里偷偷塞入一个自定义字段，记录原版的 SHA，供下次对比使用（客户端会自动忽略不认识的字段）
            artifact["original_sha"] = source_sha

    # 4. 保存新的 catalog.json
    final_json_path = os.path.join("outputs", "catalog.json")
    with open(final_json_path, 'w', encoding='utf-8') as f:
        json.dump(source_data, f, ensure_ascii=False, indent=2)
        
    print(f"🎉 全部处理完成！准备发布到 Release。")

if __name__ == "__main__":
    main()
