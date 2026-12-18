# Integrasi layanan eksternal

Tidak ada kunci bawaan. Jangan memakai kredensial milik server asal. Semua pembayaran dinonaktifkan pada instalasi baru. Harga paket ditentukan server melalui COIN_PACKAGES. Contoh harga dan item hanya untuk pengujian.

## Saldo manual

Ubah PAYMENT_METHODS menjadi `manual` untuk uji internal lalu buat ulang kontainer. POST `/api/wallet/topup` dari akun anggota dengan contoh berikut.

```json
{"method":"manual","coins":100,"idempotency_key":"order-local-001"}
```

Opsional, tambahkan properti proof berisi PNG atau JPEG base64 tanpa prefiks data URI. Total JSON maksimum 1 MiB. Admin lain melihat /api/wallet/topup/pending dan memverifikasi pembayaran secara terpisah. POST /api/wallet/topup/{orderId}/decide dengan nilai boolean approve. Pemilik tidak bisa menyetujui pesanan sendiri. Hanya gunakan untuk lingkungan tepercaya. Jika disetujui, penambahan koin dan perubahan status berada dalam satu transaksi. Mode ini tidak melakukan transfer uang, tidak memvalidasi bukti bank, dan tidak menyediakan layar pembayaran manual di klien lama.

## Kontrak perantara

Anda perlu membuat atau menyediakan layanan perantara sendiri sesuai penyedia yang Anda pilih. BRIDGE_URL adalah URL dasar HTTPS perantara tersebut. BRIDGE_TOKEN berisi rahasia untuk mengakses perantara. Jangan isi BRIDGE_URL dengan URL vendor sembarang karena kontrak ini khusus. Setiap permintaan memakai POST JSON, header Bearer dan batas waktu 6 detik. Perantara wajib memverifikasi otorisasi, tanda tangan dan status dari penyedia aktual. Jangan menjadikan status yang dikirim pengguna sebagai konfirmasi pembayaran.

| Jalur setelah BRIDGE_URL | Masukan | Balasan JSON yang diperlukan |
|---|---|---|
| /payments/create | reference, method, amount_idr, coins | gateway_id dan qris_payload untuk QRIS, atau crypto_address dan crypto_amount_text untuk Binance Pay. Opsional pay_amount dan expires_at |
| /payments/check dan /payments/cancel | reference, gateway_id, method | Tiga identitas yang sama, currency bernilai IDR, amount_idr angka sesuai harga pesanan dan status pending, paid, cancelled, rejected atau expired |
| /payments/qr | reference, gateway_id, method | gif_base64 berisi GIF kode QR yang sah |
| /binance/test | objek kosong | Status konfigurasi tanpa rahasia. Gunakan HTTP non-2xx jika koneksi atau kredensial gagal |
| /tokens/order | reference, invite_code, amount_b | accepted bernilai true dan reference yang sama setelah pemrosesan diterima |
| /translate | target, texts, source jika ada | texts berupa daftar terjemahan sesuai urutan |
| /transcribe | mime dan audio base64 | text berisi transkrip |

- Gunakan PAYMENT_METHODS=qris,binance_pay hanya sesudah perantara siap. Untuk Binance Pay, admin perlu mengaktifkan konfigurasi lewat POST /api/admin/binance-pay dengan `{"enabled":true}`. DELETE menonaktifkan konfigurasi di aplikasi. Kredensial vendor tetap di perantara. Formulir penyimpanan kunci lama tidak didukung. Untuk metode manual bersamaan tambahkan manual dalam daftar dipisah koma tanpa spasi.
- Pesanan otomatis bertambah saldo ketika /check atau /cancel mengembalikan status paid yang cocok dari perantara. Tidak ada webhook vendor atau rekonsiliasi mandiri. Jika klien berhenti memeriksa pesanan, diperlukan proses rekonsiliasi eksternal. Wajib batasi reference menjadi unik per instalasi, tolak penggunaan ulang dengan nominal berbeda dan pastikan perantara idempoten saat terjadi kegagalan jaringan.
- TOKEN_SHOP=1 meneruskan pesanan token melalui perantara. Harga contoh 20 koin per 1B. Kode undangan dan jumlah dikirim keluar. Tidak ada sinkronisasi lanjutan atas status pengiriman token. Konfigurasi penerjemah atau transkripsi akan mengirim teks atau rekaman ke perantara. Peroleh izin pengguna sesuai kebutuhan.
- Respons 503 menandakan layanan belum dikonfigurasi atau dinonaktifkan, 502 menandakan penyedia gagal atau data tidak sesuai. Tidak ada pembayaran sungguhan dalam rangkaian pengujian.
