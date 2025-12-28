# Vortex Run — Multiplayer MVP

## Kurulum ve Çalıştırma
1) Klasöre gir:
   - `cd vortex-run-mvp`
2) Bağımlılıkları yükle:
   - `npm install`
3) (Opsiyonel) Admin key belirle:
   - Windows (PowerShell): `$env:ADMIN_KEY="gizli-sifre"`
   - Linux/Mac: `export ADMIN_KEY="gizli-sifre"`
4) Başlat:
   - `npm start`
5) Tarayıcıda aç:
   - Oyun: `http://localhost:3000`
   - Admin: `http://localhost:3000/admin/<ADMIN_KEY>` (Varsayılan key: `changeme`)

## Mimari Notlar
- Server Tick: 30Hz
- Client Render: 60Hz (Interpolasyonlu)
- Privacy: Görünmezlik (Invisibility) tam gizlilik sağlar, veri client'a gitmez.
