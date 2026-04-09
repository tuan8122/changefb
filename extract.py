import re

email_regex = re.compile(r'^([a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+)$')
phone_regex = re.compile(r'^0\d{8,10}$')

# Quillbot extraction
quill_out = []
try:
    with open(r'C:\Users\Admin\Downloads\quillbot.com.txt', 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            # Split by ':' or ' : ' or ' | '
            # To handle cases like url : email : pass
            parts = [p.strip() for p in re.split(r':|\||\s+PASSWORD\s*', line)]
            for i, p in enumerate(parts):
                p = p.replace('USERNAME', '').strip()
                match = email_regex.match(p)
                if match and i + 1 < len(parts):
                    password = parts[i+1].strip()
                    if password.startswith('PASSWORD'):
                        password = password.replace('PASSWORD', '').strip()
                    if password:
                        quill_out.append(f"{match.group(1)}:{password}")
                    break
except Exception as e:
    print(f"Error processing quillbot: {e}")

quill_out = list(dict.fromkeys(quill_out))
with open(r'd:\python\changefb\quillbot_email_pass.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(quill_out))

# Vieon extraction
vieon_out = []
try:
    with open(r'C:\Users\Admin\Downloads\vieon.txt', 'r', encoding='utf-8', errors='ignore') as f:
        for line in f:
            line = line.strip()
            parts = [p.strip() for p in re.split(r':|PASSWORD', line, flags=re.IGNORECASE)]
            for i, p in enumerate(parts):
                match = phone_regex.match(p)
                if match and i + 1 < len(parts):
                    password = parts[i+1].strip()
                    # Filter out URLs and garbage
                    if password and len(password) > 0 and not password.startswith('//') and 'url' not in password.lower():
                        vieon_out.append(f"{match.group(0)}:{password}")
                    break
except Exception as e:
    print(f"Error processing vieon: {e}")

vieon_out = list(dict.fromkeys(vieon_out))
with open(r'd:\python\changefb\vieon_phone_pass.txt', 'w', encoding='utf-8') as f:
    f.write('\n'.join(vieon_out))

print(f'Done. Extracted {len(quill_out)} from quillbot, {len(vieon_out)} from vieon')
