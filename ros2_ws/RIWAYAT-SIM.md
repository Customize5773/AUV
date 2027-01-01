# Riwayat hasil uji simulator (dipindah dari CARA-RUNNING.md, 19 Des)

Lulus = JSON berisi `passed: true`. Uji berulang kualifikasi (17 Des): **12/12 lulus** termasuk arus 2 cm/s; setelah putar balik kapal mundur ≤1,2 m bila gate belum terlihat (dulu berbalik terlalu dekat gate → `gate_not_found`); `stationary` = diam relatif terhadap air (motor mati boleh ikut arus, rulebook tidak mewajibkan diam), batas tetap 1 cm/20 sampel. ARENA (13 Des): lulus penuh (3 flare, drum biru, Surfacing Square), error posisi maks 0,62 m; dengan koreksi landmark (gate/flare/drum) + estimasi arus: uji berulang 15 Des 5/5 lulus (nominal ×2, susunan 1 `a-prior`, redup, arus 2 cm/s); square punya penanda di dua sisi, kapal memilih sisi dekat; checker kini menunggu vonis referee sebelum menilai (dulu bisa membaca hasil terlalu cepat); `a-pinger-91` (extended) kini mengambil bola dengan elektromagnet berkabel (lihat bagian Magnet); controller JSON mencatat offset/arus/pose per state; massa/hambatan di `config/dynamics.yaml` perlu dikalibrasi di kolam untuk kapal asli, arus tidak terukur. Hapus `--gui --pov` untuk jalan tanpa jendela.

Catatan air (17 Des): warna air + rasio redam kanal RGB diukur dari frame asli, kekuatan redam (`water_attenuation`) dan kecerahan
dicocokkan agar rata-rata warna dan kontras gambar simulasi = frame asli kolam SAUVC (warna cocok, kontras 20 vs 38 karena adegan
simulasi polos — garis lintasan/pantulan cahaya dasar belum ada).
Kolam seperti foto rulebook (17 Des): garis lintasan biru tua (10 lintasan @2,5 m, ujung T 2 m dari dinding), keramik + dinding biru muda,
air SAUVC jernih (`water-sauvc.json`, redam 0,06/m: gate 10 m terlihat). Uji berulang 17/18 lulus (`evidence/reliability-1217-pool`);
garis lintasan tidak mengganggu deteksi drum biru; `a-pinger-91` dulu gagal `fixed_gripper_unreachable` (lama).
Pantulan cahaya dasar (kaustik statis, berulang mulus tiap 2 m) + riak permukaan 3× lebih kuat (`tools/prepare_pool_assets.py`):
kontras kamera 27 → 31 (foto rulebook 47); 3 kasus perwakilan lulus (q-nominal-91, q-current-91, a-nominal-7).
Tali pembatas lintasan (9 tali, pelampung kuning/hijau di permukaan) + pantulan permukaan (sisi bawah air terlihat, sedikit bercahaya):
pelampung kuning berbayang tampak oranye → detektor gate sim kini membuang baris oranye mendatar (>25% lebar) dan
mensyaratkan tiang tegak (tinggi ≥ 2× lebar); tanpa ini `q-current-91` gagal `outside_gate_opening` (2/2). Setelah perbaikan
3 kasus perwakilan lulus (q-nominal-91, q-current-91, a-nominal-7).
Uji berulang penuh dengan tali + permukaan (17 Des, `evidence/reliability-1217-ropes`): 17/18 lulus (12/12 kualifikasi, 5/6 ARENA);
`a-pinger-91` dulu gagal `fixed_gripper_unreachable` (lama).

### Magnet berkabel (Target Reacquisition, 17 Des)
Sama dengan kapal asli: elektromagnet tergantung kabel winch di bawah lambung (maks 0,6 m, 8 cm/s).
Topik: `/sauvc/magnet/on` (Bool) dan `/sauvc/magnet/length` (Float64, meter); telemetri `magnet_attached`, `winch_length`.
Alur misi: MAGNET_ALIGN (melayang di atas drum, z −1,54) → MAGNET_LOWER (turunkan kabel, magnet nyala) → MAGNET_RAISE (gulung) → TO_SQUARE.
Run pertama (`evidence/magnet-1217-nodvl-a-pinger-91`): ABORT `magnet_no_capture` — magnet turun 0,86 m di samping bola
(radius tangkap 4 cm).
Perbaikan 18 Des:
- Penyelarasan visual: MAGNET_ALIGN mencari bola dari z −1,09 (kamera bawah ~0,75 m di atas bola, bola ±24 px; detektor min 18 px —
  dari z −0,6 bola terlalu kecil) dengan spiral ≤1,2 m di sekitar perkiraan drum; turun ke hover hanya bila fix kamera bawah <10 cm.
  Fix ≤10 s tetap dipakai karena bayangan kapal menutup bola saat tepat di atasnya.
- Estimator: arus terestimasi kini hanya diintegrasikan ≤10 s setelah koreksi landmark terakhir (`DRIFT_HOLD`); sebelumnya arus palsu
  0,02 m/s menggeser kerangka 3 m selama hover. `a-current` (arus 2 cm/s) tetap lulus (`evidence/drifthold-1218-a-current`).
- Run `magnet-1218e`: 29 fix bola, kapal berhenti tepat di atas bola (selisih 2 cm) tapi tak turun karena fix basi → diperbaiki di atas.
Lanjutan 19 Des (semua lewat `tools/sim_safe.sh`, puncak RAM sim ±1,6–1,9 GB):
- `1219b`: kapal 3 cm di atas bola, turun, lalu naik lagi karena fix > 10 s → **kunci**: sekali turun karena fix valid, tetap di hover
  (lepas kunci hanya bila fix baru > 0,3 m).
- `1219c`: magnet menyala, kabel turun, terdekat 5,4 cm (radius tangkap 4 cm): **bola menggelinding 3,5 mm/s di dasar drum** →
  **coba ulang**: tak tertangkap 12 s → gulung, ukur ulang dari tinggi, turun lagi; maks 3 kali lalu `magnet_no_capture`.
- `1219d`: 134 fix, kapal mandek 4 cm dari bola (toleransi 3 cm) → gain dekat target 0,8 → 2,0 (< 0,2 m). Belum teruji:
- `1219e`: gagal lebih awal `payload_not_inside_selected_drum` (bola lepas di luar drum).
- 3 run berulang (`magnet-1219-rep1..3`): rep2 **bola tertangkap magnet (2 cm) dan terangkat** → TO_SQUARE → ABORT `stale_sensors`
  (skor 256, retensi ✔; penyelarasan 97 s); rep1 timeout di MAGNET_ALIGN (375 fix, tak pernah < 3 cm); rep3 `stale_sensors` di detik 22.
  Berikutnya: (1) `stale_sensors` — cek apakah `nice 10` di sim_safe penyebabnya (uji `nice -n 0`); (2) penyelarasan lambat — catat
  selisih kontroler di history untuk melihat kenapa tak mencapai 3 cm.
- `magnet-1219-rep4-nice0` (`SIM_NICE=0`): tanpa `stale_sensors`, tapi jeda sensor > 0,3 s tetap 51 kali (maks 1,31 s) → `nice` bukan
  penyebab utama; Gazebo tersendat karena CPU laptop. Magnet: ALIGN 140 s → LOWER 152 s → tak tertangkap → retry → ALIGN timeout (314 s).
- Rep4 dianalisis dengan posisi asli magnet/bola: (1) magnet nyala saat selisih asli 4,4 cm (kontroler kira < 3 cm), bergeser ke 7 cm
  saat kabel turun → luput; (2) setelah retry **deadlock**: kapal 3 mm di atas bola 145 s, magnet tak nyala — retry membuang umur fix
  tapi kapal diam di atas bola (bayangan menutupinya) → fix baru tak datang. Perbaikan: retry juga membuang fix + ulang spiral.
- `magnet-1219-rep5-retryfix`: **bola tertangkap percobaan pertama** (164 s), dibawa → FIND_SQUARE 199 s → ABORT
  `mission_or_state_timeout` (square tak ditemukan); skor 256,6 (reacquisition 60, penalti 5 sentuh drum). Retry belum teruji di run nyata.
  Blocker berikutnya: FIND_SQUARE.
- Penyebab FIND_SQUARE (rep2 & rep5): kapal mulai mencari square 11 m dari titik cari. Saat bola dipegang magnet, estimator tanpa DVL
  mengira kapal 0,62 m/s padahal asli 0,26 m/s. Akar: di sim bola yang dipegang (pose dipaksa, kecepatan 0) menempel dasar hull
  (pusat −0,12, jari-jari 0,02, dasar hull −0,10) → kontak menahan kapal: 0,5 m/s butuh 12,9 N/thruster vs 3,8 N tanpa bola (3,4×).
  Run DVL (1217b) tertutupi karena DVL mengukur kecepatan asli. Perbaikan: bola dipegang 1 cm di bawah hull (`contact_monitor.cc`).
  Catatan build: hapus symlink basi `build/sauvc_sim/config/water-pool-local.json` bila `colcon build` gagal.
- `magnet-1219-rep6-ballclear`: magnet luput di percobaan 1 (nyala saat selisih asli 9 cm), retry → kapal 9 mm di atas bola tapi
  magnet tak nyala lagi 150 s (deadlock masih ada walau fix + spiral di-reset), ABORT timeout; FIND_SQUARE tak teruji. Ditambah
  `magnet_log` (dx, dy, dz ke hover, kunci, fix segar tiap 1 s) di controller JSON untuk diagnosa → run `magnet-1220-rep7-diag`.
- `magnet-1220-rep7-diag`: bola tertangkap (162 s) tapi FIND_SQUARE tetap gagal: dengan celah 1 cm hambatan masih ~4× (0,3 m/s @ 7,1 N
  vs 0,47 m/s @ 3,5 N tanpa bola). Akar sebenarnya: bola tergulung penuh (z −0,13) berada **di dalam rahang gripper sim**
  (z −0,09…−0,26, tepat di bawah tengah hull). Perbaikan: bola dibawa menggantung `MAGNET_CARRY` 0,2 m (di bawah gripper,
  seperti kapal asli) → run `magnet-1220-rep8-carry`.
- `magnet-1220-rep8-carry`: MAGNET_ALIGN timeout. `magnet_log`: terkunci, xy 1,5 cm, tapi **dz +0,12 m tetap** 100 s — bola menggelinding
  ke dekat dinding drum, bawah gripper sim (z −0,264) menumpu bibir drum. Perbaikan: hover dihitung dari titik terendah badan
  (`BODY_BOTTOM_Z`), bukan dasar hull; sisa kabel (`MAGNET_REACH`) 0,136 m → run `magnet-1220-rep9-hover`.
- `magnet-1220-rep9-hover`: **misi DONE pertama tanpa DVL** — magnet kena percobaan 1, bola dibawa 0,73 m/s (hambatan normal),
  square ditemukan, surface. Skor 270,2 (reacquisition 60), tapi bonus square 0: surface 2 m di luar. Penyebab: posisi meleset 1,2 m
  (leg EXIT_TARGET_ZONE→TO_PICKUP) → mulai cari hanya 1,8 m dari penanda dekat (tak terdeteksi) → terkunci penanda jauh (selisih 2 m).
  Perbaikan: titik cari square u 11 → 12 (`SQUARE_SEARCH`) → run `magnet-1220-rep10-search12`.
- `magnet-1220-rep10-search12`: penanda dekat kini terdeteksi; kapal (asli) berhenti di pusat square (u 6,93 vs 7,0) tapi 5 cm dari
  target taksiran, syarat < 5 cm tak pernah terpenuhi → ALIGN_SQUARE timeout (skor 260,7). Toleransi 5 → 15 cm → `rep11-sqtol`.
- **`magnet-1220-rep11-sqtol`: LULUS PENUH tanpa DVL** (`passed: true`) — skor **290,7** (sama dengan run DVL 1217b): 3 flare berurutan,
  drop ke drum pinger, bola diambil ulang magnet (60), dibawa ke square, surface di dalam Surfacing Square (+20), selesai 212 s.
  Belum diulang; uji berulang + regresi (kualifikasi, ARENA lain) diperlukan karena titik cari/toleransi square berubah.
- **20 Des 00:57–01:48, semua tanpa DVL:** magnet a-pinger-91 ulang 3× (`magnet-1220-final1..3`): **3/3 lulus** (skor 289,8 / 290,9 /
  290,5, square +20). Regresi penuh `reliability-1220-nodvl`: **18/18 lulus** (12 kualifikasi + 6 ARENA termasuk a-pinger-91 extended);
  error posisi maks 0,48 m (arus 2 cm/s: 4,4 m, tetap lulus). Puncak RAM sim 1,96 GB.
- 2026-12-20: tali pembatas lintasan apung (lane_ropes_visual_only) dihapus dari kolam; pytest 256 lulus.
- 2026-12-20: gate kualifikasi 2027 berdiri di dasar kolam s/d permukaan (sebelumnya melayang -1..0 m), batas wasit bottom_z>-1 dihapus; pytest 256 lulus, kualifikasi lane 1 lulus 61.1 s (evidence/qual-gatefloor-1002).
- 2026-12-20 22:26–23:06: regresi --suite all setelah gate berdiri di dasar: 18/18 lulus (evidence/reliability-1220-2226-gatefloor), RAM puncak 1991 MB.
- 2026-12-20: drift estimator leg drum→pickup diukur ulang: 0,18–0,40 m (final1-3 + regresi), bukan 0,7 m lagi; pickup pakai fix kamera bola → tidak diubah.
- 2026-12-21: kapal sim = kapal asli (f0111b2e): tanpa gripper (gripper hanya profil kompak), bola awal digantung elektromagnet & jatuh saat magnet mati (`magnet_carry`), dasar badan = dasar hull −0,10 m (mesh), envelope wasit = sudut hull (sesuai bentuk asli, bukan pelonggaran). pytest 256 lulus.
  ARENA standar 210,3 (evidence/nogripper-std-0010); magnet a-pinger-91 3/3 lulus 284,9/284,8/285,8 (evidence/nogripper-magnet1..3);
  regresi --suite all 17/18 (evidence/reliability-1221-nogripper): a-nominal-91 misi DONE 210,3 tapi arena_referee segfault (−11) saat shutdown → ulang lulus bersih (evidence/nogripper-a-nominal-91-rerun). RAM puncak 1904 MB.
- 2026-12-22: ARENA drum pinger (CARA-RUNNING §2) ABORT `payload_not_inside_selected_drum`: target triangulasi akustik ikut galat estimator 0,35 m → bola jatuh 0,38 m dari pusat drum (evidence/user-repro-pinger-chk-1157). Perbaikan: dekat pinger (sudut < 37°) titik jatuh = arah TDOA + beda kedalaman ke `PINGER_Z` −1,85 (knob) relatif kapal. pytest 257.
  Tes semua perintah §2 tanpa GUI (evidence/sec2-1222-1521): kualifikasi ✔, kualifikasi air SAUVC ✔, drum biru ✔ 210,3, drum pinger ✔ 208,0, manual extended menyala tanpa error.
  Magnet extended a-pinger-91 setelah perbaikan: lulus 285,9 (evidence/pinger-near-a-pinger-91).
  Regresi --suite all setelah perbaikan pinger: 18/18 lulus tanpa crash (evidence/reliability-1222-pingerfix), RAM puncak 1857 MB.
- 2026-12-22: tes perintah CARA-RUNNING §3–6: trial video (video_run_sim, naik ke z −0,02) ✔, topic health/surface_hold ✔, bag record ✔ (evidence/sec46-1638); kualifikasi GUI+POV lulus 61,1 s (evidence/qual-nv5jBQ). §5 magnet/regresi/ARENA GUI teruji sebelumnya.
- 2026-12-22: penalti 5 (hull sentuh bibir drum saat ambil ulang): turun ke hover kebablasan 4 cm = celah MAGNET_HOVER .04 → .08. Magnet a-pinger-91 3/3 lulus 290,7/289,9/291,0 penalti 0 (evidence/hover8-magnet1..3); pytest 257.

## 2026-12-22 23:14 — regresi setelah MAGNET_HOVER .08
- `evidence/reliability-1222-hover8`: 17/18; a-pinger-91 extended lulus.
- q-dim-7 gagal hanya karena command_guard segfault (−11) saat shutdown; wasit lulus 61,2 s. Rerun `evidence/hover8-q-dim-7-rerun` lulus, tanpa crash.
- Crash shutdown kedua kalinya (sebelumnya arena_referee): intermiten, belum diperbaiki.

## 2026-12-22 23:56 — perbaikan crash shutdown (-11)
- Penyebab: teardown rclpy/DDS kadang segfault saat semua node mati bersamaan (command_guard, sebelumnya arena_referee). Tidak terreproduksi sendirian (0/30).
- Perbaikan: `runtime.hard_exit()` (kirim nol, jeda .2 s, `os._exit(0)`) di runtime, arena_runtime, perception, physical_runtime, water_optics; exception tetap keluar error.
- Regresi `evidence/reliability-1222-hardexit`: 18/18, 0 proses mati, RAM 2248 MB. pytest 257.

## 2026-12-23 01:45 — jalur retry magnet teruji
- Knob uji `SAUVC_MAGNET_MISSES=N` (arena.py → ArenaPhysics `magnet_misses`): N nyala pertama magnet tidak menangkap bola.
- `evidence/magnet-miss1-0137` (N=1, a-pinger-91): ALIGN→LOWER→luput→ALIGN→LOWER→RAISE→DONE, **lulus**, skor 289,4, penalti 0. pytest 257.

## 2026-12-23 — kapal vision-only + rulebook 2027.4.1
- Kapal asli tanpa hydrophone: extended default vision (drum biru + magnet); pinger hanya via `--prefer-pinger`. `evidence/vision-ext-91` lulus 269,2 (acq 30, reacq 60, pen 0).
- Regresi 19 kasus (tambah a-vision-91) `evidence/reliability-1223-vision`: 19/19, 0 crash, RAM 2496 MB.
- Rulebook 2027.4.1 (23 Nov 2026) dicek: skor/penalti sim cocok. Gate kualifikasi kembali **menggantung** dari permukaan s/d −1 m ("hanging from the water surface", ~100 cm), wasit tolak lewat bawah; label versi 2027.4.1.
- Regresi kualifikasi gate menggantung `evidence/reliability-1223-gatehang`: 12/12, 0 crash. pytest 257.

## 2026-12-27 — flare diacak (scene_variant 2)
- Rulebook 2027.4.1 dicek ulang: tidak berubah. Flare "could be located anywhere within the main arena" → varian 2 (biru 13,5/12; merah 19,5/8; kuning 14/18).
- `evidence/flare-v2`: **lulus** 210,4, bonus urutan flare 60, penalti 0. Validasi varian kini per edisi. Suite regresi + `a-flare2` (20 kasus). pytest 257.

## 2026-12-27 18:10 — regresi 20 kasus
- `evidence/reliability-1227-all20`: 19/20. q-current-42 gagal: **Gazebo (ign) segfault saat startup**, bukan kode misi.
- Backtrace (apport core, `q-current-42-ign-backtrace.txt`): crash di `getenv("IGN_TRANSPORT_TOPIC_STATISTICS")` dalam libignition-transport11 — race getenv/setenv di Gazebo Fortress; plugin sauvc tidak ada di stack dan tidak memanggil setenv.
- Langka & lama: 15× di bukti sejak Nov. Rerun `evidence/all20-q-current-42-rerun` lulus, tanpa crash. Tidak diubah.
- Regresi kini mengulang **sekali** kasus yang Gazebo-nya mati sebelum misi mulai (state ''/WAIT/WAIT_READY); bukti pertama dipindah ke `<output>/ign-crash/`, hasil ditandai `ign_crash_rerun`. Crash setelah misi berjalan tetap gagal. Tes + cek pada bukti nyata. pytest 258.
- `evidence/winch-sdf-1229` (extended vision + magnet): **lulus**, acq 30, reacq 60, flare 60 + urutan 60.
- 2026-12-27 20:41: misi kapal asli lengkap (extended vision + magnet) dengan flare diacak (varian 2) `evidence/vision-ext-flare2`: **lulus** 270,5 (acq 30, reacq 60, bonus urutan flare 60, penalti 0). Aturan sentuh flare oranye = abort sudah ada + teruji.

## 2026-12-29 — winch dari satu sumber
- `kWinchZ`/`kWinchMax` di contact_monitor.cc kini dibaca dari SDF (`winch_z`, `winch_max`) yang ditulis arena.py dari `vehicle_geometry.py`. Ukuran kapal asli cukup diisi di satu file. Tes cek nilai SDF. pytest 258.
- `evidence/winch-sdf-1229` (extended vision + magnet): **lulus**, acq 30, reacq 60, flare 60 + urutan 60.

## 2026-12-31 — hull ukuran kapal asli 48 × 40,5 × 20 cm
- Mesh sauvc_2027_v1 diskala x,y (tinggi 20 cm tetap); provenance + tes ikut. pytest 258.
- Regresi kualifikasi `evidence/reliability-1231-hull48`: **12/12 lulus** (q-current-91 diulang terpisah: `evidence/reliability-1231-hull48-current91`, kualifikasi 60,6 s), finish ~61 s (arus ~63,5 s), sama dengan 1223-gatehang. Kontak hanya start di dinding (normal).

## 2027-01-02 — drum hint, flare 2,6 cm, batas jarak jangkar
- Regresi arena `evidence/reliability-0102-0221-drumhint-arena`: 7/8 (a-current `stale_sensors` karena jaringan laptop putus, 750× `Network is unreachable`); ulang `evidence/case-0102-0327-a-current` lulus 226,9 s.
- MAGNET_ALIGN lama (GUI 100 s, a-vision-91 54 s): log inovasi baru (`innovation_log` di controller.json) menunjukkan **orange_flare dari ~19 m** jadi jangkar → kerangka geser 0,9 m saat keluar zona drum → bola dicari di titik salah. Fix: `ANCHOR_RANGE=15` m di arena_mission.py (landmark lebih jauh diabaikan). Tes `test_far_landmark_is_not_anchor`. pytest 262.
- `evidence/reliability-0102-0341-range15-arena`: 7/8; MAGNET_ALIGN 8 s (a-vision-91 surface 264→216 s, a-pinger-91 211→196 s).
- **Belum beres: a-flare2** gagal `flare_contact_did_not_drop_ball` (blue_flare estimasi x 13,1–13,25 vs lulus 13,44–13,51; tiang 2,6 cm terlewat di samping). A/B: dengan batas 1/2 gagal, **tanpa batas 2/2 gagal** (`case-0102-04*-flare2-*`) → bukan dari fix ini; masalah lama estimasi awal flare.
- Fix sebagian a-flare2: bearing flare dicatat sebelum filter jarak <1 m / tinggi tiang (dulu BUMP_FLARE maju buta dari dekat). Tes `test_close_flare_still_updates_bearing`, pytest 263. a-flare2 2/3 lulus (`case-0102-04*-flare2-bearing-r*`; gagal saat estimasi flare meleset 0,43 m). **Regresi penuh belum dijalankan.** Tuning arena_mission dihentikan: fokus pindah ke `auv_real` (flare berbasis bearing untuk kapal asli).
