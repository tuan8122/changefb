from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from webdriver_manager.chrome import ChromeDriverManager
import time

def login_facebook_by_cookie(cookie_raw):
    # Khởi tạo trình duyệt Chrome
    options = webdriver.ChromeOptions()
    options.add_argument("--disable-notifications") # Tắt thông báo phiền phức
    
    driver = webdriver.Chrome(service=Service(ChromeDriverManager().install()), options=options)
    
    # Bước 1: Phải vào trang Facebook trước khi add cookie
    driver.get("https://m.facebook.com") # Dùng bản mobile thường nhẹ và ít check hơn
    time.sleep(2)

    try:
        # Bước 2: Tách chuỗi cookie thành từng cặp key-value
        list_cookies = cookie_raw.split(';')
        for item in list_cookies:
            if '=' in item:
                name, value = item.strip().split('=', 1)
                cookie_dict = {
                    'name': name,
                    'value': value,
                    'domain': '.facebook.com'
                }
                driver.add_cookie(cookie_dict)
        
        # Bước 3: Làm mới trang để nhận diện đăng nhập
        print("Đang nạp cookie và đăng nhập...")
        driver.get("https://www.facebook.com")
        time.sleep(5)
        
        # Kiểm tra nhanh
        if "checkpoint" in driver.current_url:
            print("⚠️ Cảnh báo: Tài khoản bị Checkpoint (xác minh danh tính)!")
        else:
            print("✅ Đăng nhập hoàn tất!")
            
    except Exception as e:
        print(f"Có lỗi xảy ra: {e}")
    
    # Giữ trình duyệt mở để bạn sử dụng
    input("Nhấn Enter để đóng trình duyệt...")
    driver.quit()

# --- CHỖ ĐỂ BẠN DÁN COOKIE ---
cookie_input = input("Dán chuỗi Cookie của bạn vào đây: ")
login_facebook_by_cookie(cookie_input)