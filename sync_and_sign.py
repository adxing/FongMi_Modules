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
MY_SOURCE_URL = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/catalog_source.json"

KEYSTORE_PASS = os.environ.get('KEYSTORE_PASSWORD')
KEY_ALIAS = os.environ.get('KEY_ALIAS')
KEY_PASS = os.environ.get('KEY_PASSWORD')
APKSIGNER = os.environ.get('APKSIGNER')

def download_file(url, path):
    print(f"⬇️ 尝试下载: {url}")
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req) as response, open(path, 'wb') as out_file:
            out_file.write(response.read())
        return True
    except Exception as e:
        print(f"  (未找到或下载失败)")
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

    # 1. 下载最新原版 JSON
    if not download_file(SOURCE_URL, "catalog_new_source.json"):
        print("❌ 无法获取源 catalog.json，停止运行。")
        return
        
    with open("catalog_new_source.json", 'r', encoding='utf-8') as f:
        source_data = json.load(f)

    # 2. 尝试下载你上次保存的原版 JSON（作为比对基准）
    old_source_data = {}
    if download_file(MY_SOURCE_URL, "catalog_old_source.json"):
        with open("catalog_old_source.json", 'r', encoding='utf-8') as f:
            old_json = json.load(f)
            # 建立索引：{ "文件名": "原版SHA256" }
            for mod in old_json.get("modules", []):
                for art in mod.get("artifacts", []):
                    filename = art.get("url", "").split("/")[-1]
                    if filename:
                        old_source_data[filename] = art.get("sha256", "")

    # 3. 尝试下载你上次生成的签名版 JSON（用来获取你签名后的真实 SHA 和 大小）
    my_data = {}
    if download_file(f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/catalog.json", "my_catalog.json"):
        with open("my_catalog.json", 'r', encoding='utf-8') as f:
            my_json = json.load(f)
            for mod in my_json.get("modules", []):
                for art in mod.get("artifacts", []):
                    filename = art.get("url", "").split("/")[-1]
                    if filename:
                        my_data[filename] = art

    # 4. 遍历对比并处理
    for module in source_data.get("modules", []):
        for artifact in module.get("artifacts", []):
            remote_url = artifact.get("url", "")
            new_source_sha = artifact.get("sha256", "")
            
            filename = remote_url.split("/")[-1]
            local_path = os.path.join("outputs", filename)
            
            # 【核心比对逻辑】
            # 检查文件名是否存在于旧原版JSON中，且 SHA256 是否一致
            if filename in old_source_data and old_source_data[filename] == new_source_sha:
                print(f"✅ [{filename}] 原版未更新，复用历史签名记录。")
                if filename in my_data:
                    # 直接把上次你签名的结果填入
                    artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
                    artifact["size"] = my_data[filename].get("size")
                    artifact["sha256"] = my_data[filename].get("sha256")
                else:
                    print(f"⚠️ 找不到上次签名的记录，需要重新下载签名。")
                    # 继续往下走，触发重新下载
                if filename in my_data:
                    continue
                
            print(f"🔄 [{filename}] 发现新版本或本地无记录，开始下载和签名...")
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

    # 5. 保存新的 catalog.json
    final_json_path = os.path.join("outputs", "catalog.json")
    with open(final_json_path, 'w', encoding='utf-8') as f:
        json.dump(source_data, f, ensure_ascii=False, indent=2)
        
    # 6. 把原版最新的 JSON 复制到 outputs 里，作为下次比对的基准
    import shutil
    shutil.copy("catalog_new_source.json", os.path.join("outputs", "catalog_source.json"))
        
    print(f"🎉 全部处理完成！准备发布到 Release。")

if __name__ == "__main__":
    main()
