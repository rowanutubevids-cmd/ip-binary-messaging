import socket
import threading
import json
import time
import smtplib
from email.mime.text import MIMEText
import getpass

# ----------------------------
# Binary encode/decode
# ----------------------------
def text_to_binary(text: str) -> str:
    return ' '.join(format(ord(c), '08b') for c in text)

def binary_to_text(bin_str: str) -> str:
    bin_str = bin_str.replace(' ', "")
    if len(bin_str) % 8 != 0:
        bin_str = bin_str[:len(bin_str) - (len(bin_str) % 8)]
    return ''.join(chr(int(bin_str[i:i+8], 2)) for i in range(0, len(bin_str), 8))

# ----------------------------
# Gmail sending (SSL 465)
# ----------------------------
def send_gmail(sender_email: str, app_password: str, to_email: str, subject: str, body: str):
    msg = MIMEText(body, "plain", "utf-8")
    msg["Subject"] = subject
    msg["From"] = sender_email
    msg["To"] = to_email

    # Gmail SMTP over SSL, port 465 [1](https://hackr.io/blog/how-to-send-emails-with-python-using-gmail)[2](https://reply.io/blog/gmail-smtp-settings/)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20) as smtp:
        smtp.login(sender_email, app_password)
        smtp.sendmail(sender_email, [to_email], msg.as_string())

# ----------------------------
# JSON-over-TCP framing: one JSON object per line
# ----------------------------
def send_packet(conn: socket.socket, obj: dict):
    data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
    conn.sendall(data)

def listen_packets(conn: socket.socket, on_packet):
    buffer = ""
    while True:
        try:
            chunk = conn.recv(4096)
            if not chunk:
                print("\n[!] Connection closed by peer.")
                break
            buffer += chunk.decode("utf-8", errors="replace")
            while "\n" in buffer:
                line, buffer = buffer.split("\n", 1)
                line = line.strip()
                if not line:
                    continue
                try:
                    pkt = json.loads(line)
                    on_packet(pkt)
                except json.JSONDecodeError:
                    print("\n[!] Received malformed data.")
        except Exception as e:
            print(f"\n[!] Listen error: {e}")
            break

# ----------------------------
# Main
# ----------------------------
def main():
    print("=== Chat + Gmail Sender ===")
    name = input("Enter your name: ").strip() or "Anonymous"

    # Gmail setup (optional)
    print("\n--- Gmail setup (optional) ---")
    print("To enable /email, enter your Gmail + an App Password.")
    print("Leave blank to skip.\n")

    sender_email = input("Your Gmail address (or blank to skip): ").strip()
    app_password = ""
    if sender_email:
        app_password = getpass.getpass("Gmail App Password (hidden): ").strip()
        if not app_password:
            print("[!] No password entered. Email sending disabled.")
            sender_email = ""

    mode = input("\nHost (h) or Join (j)? ").lower().strip()
    port_in = input("Port (default 5555): ").strip()
    port = int(port_in) if port_in else 5555

    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)

    if mode == "h":
        bind_ip = input("Bind IP (default 0.0.0.0): ").strip() or "0.0.0.0"
        s.bind((bind_ip, port))
        s.listen(1)
        print(f"\n[*] Hosting on {bind_ip}:{port}")
        print("[*] Waiting for a connection...")
        conn, addr = s.accept()
        print(f"[+] Connected: {addr}")
    else:
        host = input("Enter Host IP/Domain to connect to: ").strip()
        print(f"[*] Connecting to {host}:{port} ...")
        s.connect((host, port))
        conn = s
        print("[+] Connected!")

    peer_name = {"value": "Peer"}

    def on_packet(pkt: dict):
        ptype = pkt.get("type")

        if ptype == "hello":
            peer_name["value"] = pkt.get("name", "Peer")
            print(f"\n[+] {peer_name['value']} joined.")
            print("Message: ", end="", flush=True)

        elif ptype == "chat":
            from_name = pkt.get("name", "Peer")
            bits = pkt.get("bits", "")
            decoded = binary_to_text(bits) if bits else ""

            print(f"\n[{from_name}] Received Bits: {bits}")
            print(f"[{from_name}] Decoded: {decoded}")
            print("Message: ", end="", flush=True)

        elif ptype == "info":
            print(f"\n[i] {pkt.get('msg','')}")
            print("Message: ", end="", flush=True)

    threading.Thread(target=listen_packets, args=(conn, on_packet), daemon=True).start()

    # Send hello
    send_packet(conn, {"type": "hello", "name": name, "ts": time.time()})

    print("\nCommands:")
    print("  /quit")
    print("  /email target@gmail.com message here   (one line)")
    print("  anything else = chat message (sent as binary)\n")

    while True:
        msg = input("Message: ").rstrip("\n")

        if msg.lower() == "/quit":
            break

        # ONE-LINE EMAIL:
        # /email target@gmail.com your message here
        if msg.lower().startswith("/email"):
            if not sender_email or not app_password:
                print("[!] Gmail not configured. Restart and enter Gmail + App Password.")
                continue

            parts = msg.split(" ", 2)  # ["/email", "target@gmail.com", "message..."]
            if len(parts) < 3:
                print("[!] Use: /email target@gmail.com your message here")
                continue

            to_email = parts[1].strip()
            body = parts[2].strip()
            subject = f"Message from {name}"

            try:
                send_gmail(sender_email, app_password, to_email, subject, body)
                print("[+] Email sent.")
                send_packet(conn, {"type": "info", "msg": f"{name} emailed {to_email} (subject: {subject})"})
            except Exception as e:
                print(f"[!] Email failed: {e}")
            continue

        # Normal chat message
        bits = text_to_binary(msg)
        send_packet(conn, {"type": "chat", "name": name, "bits": bits, "ts": time.time()})

    try:
        conn.close()
    except:
        pass

if __name__ == "__main__":
    main()