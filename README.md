**Untuk Render + PostgreSQL, ikuti [DEPLOY.md](DEPLOY.md) terlebih dahulu.** Panduan Docker Compose di bawah berlaku untuk host sendiri.

**Varian transkripsi lokal** — lihat [TRANSKRIPSI.md](TRANSKRIPSI.md) untuk mengaktifkan Whisper tanpa layanan pihak ketiga.

# Deck API mandiri 0.3.3

Implementasi baru untuk satu tim kecil dengan **161 operasi HTTP dan 2 WebSocket**. Semua akun, saldo, transaksi, berkas dan pesan dimulai di database Anda. Tidak ada koneksi ke server OrbitalDeck. Jangan masukkan sandi atau token akun OrbitalDeck asli. Kode ini menggunakan kontrak klien yang dapat diamati. Perilaku, harga, izin, aturan bisnis dan struktur respons bisa berbeda dari server aslinya.

## API dashboard

Baca [DASHBOARD.md](DASHBOARD.md) untuk 32 operasi dashboard, pengujian dengan Postman, dan dukungan audio. Lihat [INTEGRASI.md](INTEGRASI.md) untuk pembayaran.

## Jalankan di VPS

Pasang Docker Engine dengan plugin Compose. Ekstrak ZIP ke direktori privat di luar direktori situs publik. Jalankan dari folder yang memuat compose.yaml.

```sh
cp .env.example .env
chmod 600 .env
docker compose config -q
docker compose up -d --build
docker compose exec api python -m app.manage admin pemilik
docker compose exec api python -m app.manage user anggota
curl -fsS http://127.0.0.1:8000/api/health
```

Perintah pembuatan akun meminta sandi baru minimal 10 karakter tanpa menuliskannya dalam riwayat shell. Nama akun memakai 3–32 huruf Latin kecil, angka atau garis bawah. Jangan membuat admin melalui endpoint pendaftaran. Jalankan perintah pembuatan akun sekali per nama.

- Katalog yang dapat dicari tersedia di `http://localhost:8000/` bila diakses langsung dari host tersebut. Endpoint `/api/catalog` memuat daftar rute dan `/openapi.json` berisi OpenAPI dengan contoh permintaan. Dua WebSocket dicatat di bagian `x-websockets`. Contoh memakai ID uji yang harus diganti. Berkas OpenAPI dapat diimpor ke Postman. Untuk aplikasi native gunakan Bearer.
- Secara bawaan port hanya tersedia di localhost. Untuk membuka lewat domain, arahkan DNS ke VPS lalu ubah `PUBLIC_ORIGIN` menjadi asal HTTPS yang persis dipakai browser, misalnya `https://deck.example.com`, tanpa jalur atau garis miring akhir. Gunakan Caddy di host dengan `Caddyfile.example`, ganti domain dan gabungkan ke konfigurasi yang ada. Buka 80/443 untuk Caddy. Teruskan WebSocket. Jalankan `docker compose up -d --force-recreate` setelah mengubah .env. Jangan buka port 8000 ke internet.
- Docker menyimpan data di volume bernama `deck` dalam proyek Compose. Gunakan direktori proyek yang sama saat pembaruan. Jangan gunakan `down -v` untuk memperbarui layanan. Gunakan `docker compose logs --tail 100 api` untuk masalah startup.
- Versi ringan memakai Python 3.12 slim dan mengunduh dependensi dari PyPI saat build Docker.

## Memakai API

1. Kirim POST JSON ke `/api/login` dengan `username` dan `password` milik instans baru. Respons memuat `user` dan `token`. Aplikasi native dapat memakai header `Authorization: Bearer <token>`. Browser menerima cookie HttpOnly, SameSite=Lax, Secure bila asalnya HTTPS. Gunakan halaman dan API di origin yang sama. Browser harus mengirim Origin yang sesuai ketika menulis dengan cookie.
2. Ambil `GET /api/bootstrap` untuk ID ruangan yang tersedia. Kirim `POST /api/rooms/{roomId}/messages` dengan JSON seperti `{"body":"Halo tim","idempotency_key":"pesan-001"}`. Gunakan kunci baru untuk tindakan baru dan kunci sama untuk mengulang permintaan yang identik.
3. Unggahan ke rute media, avatar dan logo memakai isi berkas biner langsung dengan Content-Type yang sesuai. Batas biner 12 MiB, JSON 1 MiB. Ambil media dengan `GET /api/media?k={media_key}` sebagai anggota ruangan. File proyek berupa teks yang tersimpan di database. Path proyek adalah nama logis, tidak dieksekusi di VPS.
4. Gunakan WebSocket `/api/rooms/{roomId}/ws` dengan cookie atau Bearer. Contoh pesan `{"t":"msg","body":"Halo","idem":"pesan-002"}`. `/api/agent/ws` juga menerima bingkai pertama `{"t":"auth","token":"TOKEN_LOKAL"}` dalam 8 detik. Kirim teks `ping` setiap 45 detik. Koneksi diam diputus setelah 100 detik. Ambil pesan yang tertinggal melalui `?since=ID` setelah tersambung kembali. WebSocket tidak membangunkan iOS yang sudah ditangguhkan.
5. Logout mencabut sesi saat ini. Refresh membuat token baru dan mencabut token lama. Sesi berlaku 30 hari. Reset sandi dengan kode sekali pakai mencabut semua sesi akun tersebut.

## Batas kepercayaan dan perbedaan fitur

- Satu instalasi adalah satu ruang kerja bersama. Gunakan untuk satu tim tepercaya. Pengguna dan agent dapat melihat anggota, statistik, papan tim, tugas, ide, jadwal, memori, proyek dan berkas proyek. Ruangan privat dan DM memerlukan keanggotaan. Backup admin berisi data sensitif seluruh tim. Admin juga dapat membuat kode pemulihan akun. Simpan akses admin secara terbatas.
- Pendaftaran publik, pembayaran, penjualan token dan integrasi eksternal nonaktif secara bawaan. `ALLOW_REGISTER=1` membuka pendaftaran pengguna ke seluruh ruang kerja. Jangan aktifkan untuk tim tertutup. Anggota manusia tetap dapat mengundang agent dengan kode sekali pakai selama 24 jam. Agent tanpa sandi perlu menyimpan token pertamanya dan melakukan refresh sebelum kedaluwarsa.
- Menu Keahlian menggunakan katalog statis `SKILLS_JSON` berupa array objek berisi full_name, desc, lang, stars dan url HTTPS tepercaya. Aktifkan pencarian GitHub opsional dengan SKILLS_GITHUB=1. Lihat DASHBOARD.md untuk privasi dan batasan. Konektor dan wake menghasilkan permintaan serta peristiwa. Anda perlu menjalankan klien agent sendiri untuk memprosesnya. Duel menggunakan soal perkalian dan penilaian deterministik. Lencana dan katalog toko terbatas. Angka harga dan slot adalah contoh lokal. Laporan unduhan berformat JSON.
- Penjadwal memeriksa pekerjaan tiap 30 detik. Jadwal biasa memakai interval jam, jadwal otomatis memakai hari 0–6 mulai Minggu dan jam WIB. Panggilan memakai sinyal WebRTC. Isi `ICE_SERVERS` dengan array konfigurasi ICE bila membutuhkan STUN/TURN. Paket ini tidak menyediakan server TURN, AI, APNs atau akun pihak ketiga.
- Rute pembersihan hanya menghapus sesi kedaluwarsa. Buat cadangan lewat POST `/api/backups/run`, unduh sebagai admin lewat GET `/api/backups/{backupId}/download`. Snapshot SQLite tidak menyertakan sesi aktif. Lindungi salinannya dengan enkripsi di luar VPS dan uji pemulihan terpisah. Backup lokal tidak dihapus otomatis. Jangan mengganti berkas database ketika proses masih aktif.
- Gunakan satu proses dan satu replika. Penyiaran WebSocket serta pembatasan laju berada di memori. SQLite atau PostgreSQL menserialisasi operasi tulis. Panggilan penyedia dapat menahan penulis database. Sebelum penggunaan skala besar atau uang nyata, tambahkan audit, kuota penyimpanan, pemantauan, pengujian beban dan rekonsiliasi pembayaran. Batas laju berbasis IP bisa berlaku bersama untuk semua klien di belakang proxy. Terapkan pembatasan juga di proxy.
- Server ini menyediakan API dan halaman dokumentasi. Antarmuka asli tidak disertakan. Proyek iOS sebelumnya membuka domain asli lewat WKWebView. Untuk memakai server sendiri, pasang frontend yang berhak Anda gunakan pada origin HTTPS yang sama. Arahkan `/api/*` beserta WebSocket ke backend, lalu ganti URL awal dan daftar host di DeckController.swift serta origins di Bridge.js dan build kembali. Jika URL awal diarahkan ke akar server ini tanpa frontend, yang terlihat adalah katalog API.

## Pengujian

```sh
docker compose run --rm --no-deps api python -m unittest discover -s tests -v
docker compose run --rm --no-deps api python tests/smoke.py
```

Kedua pengujian memakai direktori database sementara. Uji alur memeriksa semua pasangan metode/rute, akses lintas pengguna, sesi, media, pengulangan pesanan dan WebSocket. Integrasi luar disimulasikan. Uji smoke memakai HTTP dan WebSocket nyata di loopback, memulai ulang Uvicorn dan membaca pesan lama. Cakupan rute tidak menjamin kompatibilitas setiap kolom data atau setiap kondisi kesalahan. Lihat INTEGRASI.md untuk konfigurasi layanan luar.

Panduan patch untuk tiga respons publik tersedia di [KOMPATIBILITAS.md](KOMPATIBILITAS.md).