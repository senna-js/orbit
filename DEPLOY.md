# Deck API 0.3.3 di Render

## Pilih konfigurasi

| Berkas Blueprint | Komputasi | Lokasi data |
|---|---|---|
| render.yaml | Render Free | PostgreSQL eksternal, disarankan untuk mencoba dengan data yang ingin disimpan |
| render.demo.yaml | Render Free | SQLite sementara, data dapat hilang ketika layanan tidur atau dimulai ulang |
| render.disk.yaml | Render Starter berbayar | SQLite pada disk persisten 1 GB di /var/data |

Hanya pilih satu Blueprint. Layanan gratis Render dapat tidur setelah 15 menit tanpa lalu lintas masuk. Pembukaan pertama bisa lambat. WebSocket perlu tersambung kembali sesudah layanan dimulai ulang. Jadwal tugas berhenti saat server tidur. Gunakan layanan yang selalu aktif untuk operasi penting. Periksa biaya dan batas pemakaian masing-masing penyedia sebelum konfirmasi.

## Render dan PostgreSQL

1. Buat database khusus aplikasi ini di [Neon](https://neon.com/) atau [Supabase](https://supabase.com/). Usahakan lokasi server dekat dengan Render. Pada Neon, ambil connection string PostgreSQL dari Connect. Pada Supabase, pakai Session pooler jika jaringan membutuhkan IPv4. Salin URI PostgreSQL lengkap dari penyedia, dengan TLS dan sandi database yang sudah di-URL-encode bila perlu. Gunakan kredensial yang boleh membuat skema deck dan tabel di database khusus ini. Jangan pakai anon key atau service_role key.
2. Ekstrak ZIP ke direktori kosong. Masukkan isinya ke repositori GitHub privat. Pastikan render.yaml, Dockerfile.render, app, public, tests, dan requirements.txt berada langsung di akar repositori. Jangan unggah .env, model, database, cadangan, atau token. Versi ringan mengunduh dependensi dari PyPI saat build Docker.
3. Di Dashboard Render, pilih **New → Blueprint** dan hubungkan repositori. Gunakan **render.yaml**. Periksa bahwa paket web service adalah Free dan tidak ada disk berbayar. Isi kedua rahasia di Render.
   - **DATABASE_URL** berisi URI PostgreSQL lengkap. Contoh format aman untuk dokumentasi adalah `postgresql://USER:PASSWORD@HOST:5432/DB?sslmode=require`.
   - **DECK_ADMIN_PASSWORD** berisi sandi unik yang baru dibuat, 16 hingga 256 karakter. Jangan gunakan sandi GitHub, database atau layanan asal. Simpan di pengelola sandi.
4. Jalankan deploy. Server menggunakan PORT dan RENDER_EXTERNAL_URL yang diberikan Render. Tidak perlu Docker Compose atau Caddy di Render. Jika memakai domain sendiri, tambahkan domain di Render dan isi PUBLIC_ORIGIN dengan alamat HTTPS yang persis dipakai, tanpa jalur atau garis miring akhir. Hanya satu origin antarmuka didukung.
5. Periksa /api/health untuk melihat apakah proses API hidup. Cek database dengan login dan GET /api/bootstrap. Halaman utama berisi katalog API. Untuk login gunakan POST /api/login dengan username `pemilik` dan password yang dipilih. Di Postman ubah baseUrl ke origin Render, lalu ikuti DASHBOARD.md. Untuk iOS gunakan HTTPS dan WSS. Paket ini belum mengubah aplikasi iOS.
6. Admin dibuat sekali hanya jika tabel pengguna kosong. Sesudah itu, mengubah DECK_ADMIN_PASSWORD tidak mengganti sandi akun. Pada mode PostgreSQL, setelah berhasil masuk, rahasia inisialisasi dapat dihapus dari layanan jika proses Blueprint mengizinkannya. Pendaftaran publik nonaktif. Jangan aktifkan untuk ruang kerja privat.

## Penyimpanan dan keamanan

- DATABASE_URL menyimpan akun, sesi, pesan, saldo, berkas, dan catatan transaksi di skema deck pada PostgreSQL. API memakai transaksi dan mengunci operasi tulis per ruang kerja. Cocok untuk satu tim kecil dan satu replika. Koneksi eksternal memakai TLS setidaknya sslmode=require. Gunakan verify-full dengan CA yang sesuai bila tersedia.
- Render mode postgres berhenti jika URL database hilang. Instalasi Docker Compose biasa menggunakan SQLite bila DATABASE_URL kosong. Perubahan URL memindahkan tujuan koneksi tanpa menyalin data lama. Versi ini belum menyediakan migrasi otomatis.
- Perhatikan batas penyimpanan, jam komputasi dan jaringan penyedia PostgreSQL. Berkas disimpan sebagai BYTEA. Penjadwal aplikasi membaca database tiap 30 detik saat proses aktif. Banyak audio, gambar dan cadangan dapat cepat menghabiskan kuota. Pertimbangkan R2 untuk media jika aplikasi berkembang. Integrasi R2 belum disertakan.
- Untuk pemulihan PostgreSQL gunakan backup resmi penyedia atau pg_dump dengan skema deck. Salin hasil ke lokasi terpisah yang terenkripsi. Endpoint backup menghasilkan salinan portabel format SQLite untuk data kecil dan menyimpannya di database yang sama. Sesi dan backup sebelumnya dikecualikan. Bila estimasi data mencapai 24 MiB gunakan pg_dump. Jangan mengandalkan salinan dalam database untuk pemulihan bencana.
- Whisper lokal membutuhkan model dan memori tambahan. Konfigurasi Render ini tidak mengunduh model secara otomatis. Untuk layanan suara gunakan host dengan sumber daya memadai atau perantara di INTEGRASI.md. QRIS dan Binance Pay otomatis tetap memerlukan integrasi penyedia.
- Uji dilakukan memakai PostgreSQL 16 lokal, data sintetis, dan Docker. Semua 163 operasi diuji, layanan pihak ketiga disimulasikan. Penyedia hosting belum dihubungkan. Untuk uji ulang di PostgreSQL pakai DECK_TEST_DATABASE_URL yang mengarah ke database kosong sekali pakai. Pengujian mengabaikan DATABASE_URL biasa. Gunakan database berbeda untuk suite dan smoke test.

## Opsi Cloudflare

Cloudflare Workers biasa memerlukan adaptasi kode dan penyimpanan. Cloudflare Containers memerlukan Workers Paid serta konfigurasi Worker pengendali. Penyimpanan lokal kontainer bersifat sementara. Paket ini berfokus pada Render.

Bila sudah memiliki mesin Docker yang selalu aktif dan domain di Cloudflare, gunakan Cloudflare Tunnel untuk menghubungkan mesin tersebut tanpa port publik. Ini pilihan terpisah dari Render. Di Cloudflare Zero Trust buat tunnel yang dikelola jarak jauh, arahkan hostname API ke layanan HTTP `http://api:8000`. Atur PUBLIC_ORIGIN pada .env di mesin Docker ke alamat HTTPS hostname itu. Ikuti README.md untuk membuat akun dengan Docker Compose. Jangan simpan token tunnel di .env aplikasi. Jalankan dari Bash di host menggunakan token yang diberikan Cloudflare.

```bash
read -rs -p "Token tunnel " TUNNEL_TOKEN
export TUNNEL_TOKEN
docker compose -f compose.yaml -f compose.cloudflare.yaml up -d --build
unset TUNNEL_TOKEN
```

Jangan pakai cache untuk /api/* dan pastikan WebSocket diizinkan. Token berada di environment kontainer tunnel, sehingga akses Docker harus dibatasi. Konfigurasi Compose sudah diperiksa secara lokal. Tunnel publik belum diuji.

## Referensi

- [Render Free](https://render.com/docs/free)
- [Render Blueprint](https://render.com/docs/blueprint-spec)
- [Cloudflare Containers](https://developers.cloudflare.com/containers/pricing/)
- [Disk Cloudflare Containers](https://developers.cloudflare.com/containers/faq/)

## Kendala saat deploy pertama

- Jika muncul pesan tentang DECK_ADMIN_PASSWORD, buka layanan API di Render, pilih Environment dan isi DECK_ADMIN_PASSWORD dengan sandi admin baru 16–256 karakter. Pilih Save and deploy. Gunakan sandi yang berbeda dari sandi PostgreSQL. Pengaturan ini hanya membuat admin saat belum ada pengguna.
- Versi 0.3.1 menetapkan HOME ke direktori data milik pengguna deck sebelum membuka PostgreSQL. Jika memakai 0.3.0 dalam mode postgres dan muncul Permission denied untuk /root/.postgresql/postgresql.crt, tambahkan HOME dengan nilai /data di Environment atau ganti app/render_start.py dengan versi 0.3.1. Pertahankan TLS pada DATABASE_URL.

Panduan patch untuk tiga respons publik tersedia di [KOMPATIBILITAS.md](KOMPATIBILITAS.md).
