import socket
import datetime

def scan_ports(target, start_port, end_port):
    print(f"\n[+] Scanning Target: {target}")
    print(f"[+] Port Range: {start_port}-{end_port}")
    print("----------------------------------")

    start_time = datetime.datetime.now()

    try:
        for port in range(start_port, end_port + 1):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            socket.setdefaulttimeout(0.5)
            result = sock.connect_ex((target, port))
            if result == 0:
                print(f"[OPEN] Port {port} is open ✅")
            sock.close()
    except KeyboardInterrupt:
        print("\n[-] Scan cancelled by user.")
        return
    except socket.gaierror:
        print("[-] Hostname could not be resolved.")
        return
    except socket.error:
        print("[-] Could not connect to server.")
        return

    end_time = datetime.datetime.now()
    total_time = end_time - start_time
    print("----------------------------------")
    print(f"[✔] Scan Completed in: {total_time}")

def main():
    print("Kali Linux Style Port Scanner (Python)")
    print("----------------------------------")

    target = input("Enter target IP or hostname: ").strip()
    try:
        start_port = int(input("Enter start port: "))
        end_port = int(input("Enter end port: "))
    except ValueError:
        print("Invalid port range input. Please enter valid numbers.")
        return

    scan_ports(target, start_port, end_port)

if __name__ == "__main__":
    main()
