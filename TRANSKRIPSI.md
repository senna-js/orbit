# Uji pesan suara bahasa Indonesia

Varian ini menambahkan opsi Whisper Base multilingual di dalam kontainer API. Backend lama tetap terpisah. Model lokal dipilih hanya jika WHISPER_MODEL_PATH disetel melalui compose.whisper.yaml. Tidak perlu API key. File model diunduh sekali dari Hugging Face dan SHA-256 diperiksa sebelum digunakan. Server tetap memerlukan CPU dan RAM untuk pengenalan suara.

## Instalasi Linux amd64

Gunakan direktori proyek Compose yang konsisten agar volume database tidak berubah. Cadangkan dahulu sebelum memperbarui instalasi. Untuk instalasi baru saja, salin .env.example ke .env dan atur PUBLIC_ORIGIN sesuai README.

```sh
sh download-model.sh
docker compose -f compose.yaml -f compose.whisper.yaml up -d --build
```

Gunakan kedua opsi -f saat membuat ulang kontainer agar Whisper tetap aktif. Pengaturan bridge untuk terjemahan dan pembayaran tetap terpisah. Bila model tidak ditemukan, API mengembalikan 503 dan tidak mengirim audio ke bridge alternatif.

## Alur

1. Kirim audio/wav ke POST /api/rooms/{roomId}/media dalam sesi lokal yang memiliki akses ruangan.
2. Buat pesan lewat POST /api/rooms/{roomId}/messages menggunakan kind audio dan media_key hasil unggahan.
3. Kirim objek JSON kosong ke POST /api/rooms/{roomId}/messages/{messageId}/transcribe. Hasil berupa transcript dan media_duration_ms. Klien yang memanggil otomatis dapat menggunakan endpoint yang sama.
4. Transkrip disimpan bersama pesan dan dapat dilihat anggota ruangan. Permintaan ulang memakai hasil yang ada kecuali force bernilai true. Jangan mengirim audio rahasia ke ruangan bersama.

Format uji WAV PCM signed 16-bit mono 16 kHz, durasi 0,25 sampai 30 detik. Laju pemrosesan bergantung pada CPU. Model dipakai bergantian untuk setiap permintaan. Timeout klien mungkin perlu dinaikkan untuk audio panjang. Versi ini belum diuji pada suara ramai, dialek berbeda, atau penggunaan bersamaan dalam jumlah besar. Model tidak disertakan di ZIP.

Sumber model https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.bin
