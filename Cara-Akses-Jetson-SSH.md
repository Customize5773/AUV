# Akses Jetson lewat Wi-Fi roverhyd

Alur aktif: **laptop → MiFi roverhyd → Jetson**. Laptop Ubuntu ini, laptop Windows, dan Jetson sama-sama terhubung ke MiFi; kedua laptop tidak membuat hotspot. Laptop Windows dapat mengakses Jetson tanpa laptop Ubuntu menyala. Jika akses bersamaan, hindari mengedit file atau menjalankan program kendali yang sama secara bersamaan.

| Pengaturan | Nilai |
| --- | --- |
| Wi-Fi | `roverhyd` |
| User Jetson | `aero` |
| IP Wi-Fi Jetson saat diperiksa | `192.168.100.148` (DHCP, bisa berubah) |
| Alias SSH laptop | `auv-wifi` |
| Folder proyek Jetson | `/home/aero/AUV` |
| Ethernet cadangan Jetson | `192.168.2.2` |

## 1. Persiapan

1. Nyalakan MiFi dan Jetson.
2. Sambungkan laptop ke Wi-Fi **roverhyd**.
3. Tunggu Jetson tersambung otomatis. Profil roverhyd sudah memakai autoconnect, prioritas 100, dan retry tanpa batas; autoconnect AUV-Link dinonaktifkan.

Internet tidak diperlukan untuk SSH lokal. GitHub, unduhan VS Code Server, dan sebagian extension membutuhkan internet melalui MiFi.

## 2. Laptop Ubuntu ini: buka VS Code

Pada laptop Ubuntu yang sudah disiapkan, pilih **Hubungkan Jetson** di menu aplikasi, atau jalankan:

```bash
python3 /home/rasya/AUV/tools/connect_jetson.py
```

Launcher menyambungkan laptop ke roverhyd jika perlu, menunggu SSH sekitar dua menit, memeriksa folder proyek, lalu membuka VS Code. Jika gagal, baca pesan di terminal. Jika SSH key memakai passphrase, muat key ke ssh-agent terlebih dahulu.

Alternatif manual, dengan extension **Remote - SSH** dari Microsoft terpasang:

```bash
ssh -o ConnectTimeout=10 auv-wifi 'hostname; ls -ld /home/aero/AUV'
```

Jika muncul `aero` dan informasi folder, lanjut:

```bash
code --new-window --remote ssh-remote+auv-wifi /home/aero/AUV
```

Indikator kiri bawah harus **SSH: auv-wifi**. Jika folder belum terbuka, pilih **File → Open Folder… → /home/aero/AUV**. Terminal dan file pada jendela remote berada di Jetson; folder laptop tidak otomatis ikut berubah.

## 3. Laptop Windows: setup sekali, lalu akses

1. Sambungkan Wi-Fi Windows ke **roverhyd**.
2. Pasang **Visual Studio Code** dan extension **Remote - SSH** dari Microsoft.
3. Buka **PowerShell**, periksa SSH:

   ```powershell
   ssh -V
   ```

   Jika perintah tidak ditemukan, cari **Optional Features** di Settings dan pasang **OpenSSH Client**. Tidak perlu memasang SSH Server di Windows. [Panduan Microsoft](https://learn.microsoft.com/en-us/windows/terminal/tutorials/ssh).

4. Uji akses (ganti IP jika DHCP berubah):

   ```powershell
   ssh aero@192.168.100.148
   ```

   Pada koneksi pertama, cocokkan fingerprint dengan Jetson melalui akses yang sudah dipercaya. Dari laptop Ubuntu yang sudah bisa masuk:

   ```bash
   ssh auv-wifi 'ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub'
   ```

   Masukkan password akun **aero** jika diminta, bukan password Wi-Fi. Setelah masuk, periksa `hostname` dan `ls -ld /home/aero/AUV`, lalu ketik `exit`.

5. Di VS Code Windows tekan **Ctrl+Shift+P → Remote-SSH: Add New SSH Host…**, masukkan `ssh aero@192.168.100.148`, dan pilih konfigurasi pengguna Windows. Kemudian pilih **Remote-SSH: Connect to Host…** → alamat Jetson → **Linux** → **Open Folder… → /home/aero/AUV**.

Agar bisa memakai nama `auv-wifi` juga, buka **Remote-SSH: Open SSH Configuration File…**, pilih `C:\Users\NAMA_USER\.ssh\config`, lalu ubah/tambahkan blok host berikut (hindari duplikasi):

```sshconfig
Host auv-wifi
    HostName 192.168.100.148
    User aero
    ServerAliveInterval 15
    ServerAliveCountMax 3
```

Selanjutnya dari PowerShell:

```powershell
ssh auv-wifi
```

Atau langsung membuka proyek jika perintah `code` tersedia:

```powershell
code --new-window --remote ssh-remote+auv-wifi /home/aero/AUV
```

Konfigurasi Windows sengaja tidak memakai `IdentityFile` atau `HostKeyAlias` laptop Ubuntu. Jika login password ditolak, public key milik Windows perlu didaftarkan melalui akses Ubuntu yang sudah bekerja. Jangan menyalin private key Ubuntu. Launcher Python berbasis `nmcli` hanya untuk laptop Ubuntu, bukan Windows.

## 4. SSH terminal saja (kedua laptop)

```bash
ssh auv-wifi
cd /home/aero/AUV
```

Ketik `exit` untuk keluar. Di VS Code gunakan **Remote: Close Remote Connection** untuk menutup sesi remote.

## 5. Jika gagal tersambung

- **Timeout / No route to host:** periksa daya MiFi/Jetson, jaringan roverhyd, dan IP terbaru pada daftar perangkat MiFi.
- **IP berubah:** edit `HostName` pada blok `Host auv-wifi` di `~/.ssh/config` Ubuntu atau `C:\Users\NAMA_USER\.ssh\config` Windows. Jika memakai kedua laptop, perbarui keduanya. Reservasi DHCP di MiFi belum disiapkan.
- **Permission denied:** periksa akun `aero`, password atau SSH key. Jangan menyalin private key ke laptop lain.
- **Host key berubah:** verifikasi identitas Jetson sebelum mengganti key yang tersimpan.
- **Failed to download VS Code Server:** pastikan laptop/Jetson punya akses internet untuk memasang komponen yang sesuai versi VS Code; ini berbeda dari kegagalan SSH.

Jika perlu pemulihan, pasang Ethernet **laptop Ubuntu ini–Jetson**; alamat Ethernet sudah dikonfigurasi pada laptop ini. Jalankan dari Ubuntu:

```bash
ssh -t aero@192.168.2.2 'sudo nmcli --wait 60 connection up roverhyd'
ssh aero@192.168.2.2 'ip -4 addr show wlP1p1s0'
```

Masukkan password sudo akun `aero` saat diminta. Sesuaikan alias laptop dengan IP yang tampil, lalu ulangi tes SSH.

Konfigurasi alias yang sudah disiapkan pada **laptop Ubuntu ini**:

```sshconfig
Host auv-wifi
    HostName 192.168.100.148
    HostKeyAlias 192.168.2.2
    User aero
    IdentityFile ~/.ssh/id_ed25519
    IdentitiesOnly yes
    ServerAliveInterval 15
    ServerAliveCountMax 3
```

`HostKeyAlias` memakai identitas Jetson yang sudah dikenal melalui Ethernet pada laptop ini. Konfigurasi key ini bukan template siap pakai untuk laptop baru.

**Status 3 Desember 2026:** koneksi roverhyd, SSH, folder proyek, sesi VS Code, DNS dan HTTPS GitHub berhasil diperiksa. Laptop saat uji mengutamakan USB MiFi; Jetson memakai Wi-Fi. Akses dari laptop Windows, uji tanpa seluruh kabel, dan pemulihan setelah reboot belum dilakukan.

Metode hotspot AUV-Link sudah digantikan. Jangan menjalankan `configure-jetson.sh` lama karena script itu menonaktifkan autoconnect profil Wi-Fi lain.

Panduan operasi: [CARA-OPERASI-SSH.md](CARA-OPERASI-SSH.md).
