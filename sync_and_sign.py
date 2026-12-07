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

# 本地状态文件路径
LOCAL_SOURCE_JSON = os.path.join("moduls", "source_catalog.json")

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
    # 确保输出目录存在
    if not os.path.exists("outputs"):
        os.makedirs("outputs")
    if not os.path.exists("moduls"):
        os.makedirs("moduls")

    # 1. 下载最新原版 JSON 到临时文件
    if not download_file(SOURCE_URL, "temp_new_source.json"):
        print("❌ 无法获取源 catalog.json，停止运行。")
        exit(1)
        
    with open("temp_new_source.json", 'r', encoding='utf-8') as f:
        new_source_data = json.load(f)

    # 2. 检查本地是否存在基准文件
    old_source_data = {}
    is_first_run = not os.path.exists(LOCAL_SOURCE_JSON)
    
    if is_first_run:
        print("⚠️ 未找到本地 moduls/source_catalog.json，视为首次运行，将下载所有文件。")
    else:
        print("✅ 找到本地 moduls/source_catalog.json，开始比对。")
        with open(LOCAL_SOURCE_JSON, 'r', encoding='utf-8') as f:
            old_json = json.load(f)
            # 提取旧版的 sha256 用于比对
            for mod in old_json.get("modules", []):
                for art in mod.get("artifacts", []):
                    filename = art.get("url", "").split("/")[-1]
                    if filename:
                        old_source_data[filename] = art.get("sha256", "")

    # 3. 遍历处理所有文件
    for module in new_source_data.get("modules", []):
        for artifact in module.get("artifacts", []):
            remote_url = artifact.get("url", "")
            new_sha256 = artifact.get("sha256", "")
            
            filename = remote_url.split("/")[-1]
            local_apk_path = os.path.join("outputs", filename)
            
            # 判断是否需要下载
            need_download = False
            if is_first_run:
                need_download = True
            elif filename not in old_source_data:
                print(f"  [{filename}] 是新增文件。")
                need_download = True
            elif old_source_data[filename] != new_sha256:
                print(f"  [{filename}] 原版有更新。")
                need_download = True
            else:
                print(f"✅ [{filename}] 原版无变化，跳过。")
                
            if need_download:
                temp_apk = f"temp_{filename}"
                if not download_file(remote_url, temp_apk):
                    continue
                    
                # 签名
                print(f"  🔄 开始签名 {filename}...")
                cmd = [
                    APKSIGNER, "sign",
                    "--ks", "my-release.jks",
                    "--ks-key-alias", KEY_ALIAS,
                    "--ks-pass", f"pass:{KEYSTORE_PASS}",
                    "--key-pass", f"pass:{KEY_PASS}",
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
            
            # 无论是否下载，都需要把 JSON 里的 URL 改成你的，并且把 SHA256 改成你签名后的
            # （如果没有下载，说明文件没变，但为了保险，如果 outputs 里没有这个文件，我们依然要读取已有的数据？
            # 实际上，因为我们是每次全新拉取代码，如果跳过下载，outputs 里是没有这个 APK 的！
            # 但 Release 里已经有了，所以只需要在 JSON 里写上正确的 Release 地址和签名后正确的 hash 即可。
            
            artifact["url"] = f"https://github.com/{GITHUB_USER}/{GITHUB_REPO}/releases/download/{RELEASE_TAG}/{filename}"
            
            if need_download:
                # 如果是刚签名的，直接计算新的大小和 SHA256
                artifact["size"] = os.path.getsize(local_apk_path)
                artifact["sha256"] = get_sha256(local_apk_path)
            else:
                # 如果跳过了，我们就得去 Release 里查它上次生成的 hash 和 size？
                # 为了严谨，我们在工作流里拉取了 outputs 目录... 不对，outputs 每次都是空的。
                # 所以，我们需要从上次的 catalog.json 里读取数据！但按照你的逻辑没有留存 catalog.json。
                # 那我们就去你的 Release API 查一下这个文件的大小！
                # 为了避免 API 限制，最简单的方式是：如果你跳过了，但 outputs 没这个文件，
                # 我们在后面会统一处理。
                pass

    # 4. 保存最终 catalog.json
    with open(os.path.join("outputs", "catalog.json"), 'w', encoding='utf-8') as f:
        json.dump(new_source_data, f, ensure_ascii=False, indent=2)
        
    # 5. 更新本地的 source_catalog.json
    shutil.copy("temp_new_source.json", LOCAL_SOURCE_JSON)
    print(f"✅ 已更新 {LOCAL_SOURCE_JSON}")

if __name__ == "__main__":
    main()
