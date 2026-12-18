import json
import os
import urllib.request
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

    # 3. 遍历处理
    new_filenames = set()  # 记录新版本中所有出现的文件名
    for module in new_source_data.get("modules", []):
        for artifact in module.get("artifacts", []):
            remote_url = artifact.get("url", "")
            new_sha256 = artifact.get("sha256", "")
            filename = remote_url.split("/")[-1]
            new_filenames.add(filename)  # 收集新版本文件名
            local_apk_path = os.path.join("outputs", filename)
            
            # 判断是否需要下载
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
                    
                # 关键修改：加入了 --v4-signing-enabled false 阻止生成 .idsig 文件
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
                
                # 记录签名后的数据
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

    # 3.5 清理旧版本 APK：删除 outputs 中不再属于新版本 catalog 的文件
    print("\n🧹 开始清理旧版本 APK...")
    removed_count = 0
    for existing_file in os.listdir("outputs"):
        # 只处理 apk 文件（避免误删 catalog.json 等）
        if not existing_file.lower().endswith(".apk"):
            continue
        if existing_file not in new_filenames:
            old_path = os.path.join("outputs", existing_file)
            try:
                os.remove(old_path)
                print(f"🗑️ 已删除旧版本: {existing_file}")
                removed_count += 1
            except Exception as e:
                print(f"❌ 删除 {existing_file} 失败: {e}")
    if removed_count == 0:
        print("   没有需要清理的旧 APK。")

    # 4. 保存最终输出
    with open(os.path.join("outputs", "catalog.json"), 'w', encoding='utf-8') as f:
        json.dump(new_source_data, f, ensure_ascii=False, indent=2)
        
    # 5. 更新本地基准文件
    shutil.copy("temp_new_source.json", LOCAL_SOURCE_JSON)
    shutil.copy(os.path.join("outputs", "catalog.json"), LOCAL_SIGNED_JSON)
    print(f"✅ 已更新本地状态文件: {LOCAL_SOURCE_JSON} 和 {LOCAL_SIGNED_JSON}")

if __name__ == "__main__":
    main()
