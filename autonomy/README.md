# autonomy — kendali autonomous AUV (Jetson, kapal nyata)

Satu tempat untuk logika yang berjalan di kapal. `ros2_ws/` hanya simulator untuk **menguji dan menghasilkan** kode di sini. Arah ketergantungan satu arah: simulator mengimpor `auv_autonomy`, bukan sebaliknya.

## Isi `auv_autonomy/`
| Modul | Fungsi |
|---|---|
| `arena_mission.py` | State machine misi ARENA (`ArenaController`) |
| `qualification.py` | Misi kualifikasi (`QualificationController`) |
| `gate_detection.py`, `object_detection.py`, `tracking.py` | Persepsi dari citra dan tracking |
| `state_estimation.py` | Estimator AHRS/tekanan/DVL |
| `camera_geometry.py`, `vehicle_geometry.py`, `geometry.py` | Geometri kamera, badan AUV, sudut |
| `rules2027.py` | Geometri dan aturan lomba 2027 |
| `onboard_evidence.py` | Bukti kemajuan misi dari pose estimasi; daftar field yang masih oracle |

File lama di `ros2_ws/src/sauvc_sim/sauvc_sim/` dengan nama yang sama hanya alias 4 baris ke modul di sini. Edit di `autonomy/`, jangan di alias.

## Belum dipindahkan
- Node ROS (`arena_runtime.py`, `runtime.py`, `physical_runtime.py`, `perception.py`). Isinya masih bercampur dengan peran referee/Gazebo.
- Mixer `PropulsionController` di `dynamics.py`. Masih satu file dengan fisika simulator.

## Pekerjaan terbuka sebelum misi di kapal nyata
1. **Sebagian bukti misi masih dari referee simulator.** Sudah dihitung onboard dari pose estimasi (`onboard_evidence.py`): gate terlewati penuh, keluar target zone, pelintasan balik gate, dan selesai (diam 1 s di permukaan). Masih diisi referee di simulator (`SIM_ORACLE_FIELDS`): `fallen_flares`, `payload_in_blue`, `payload_in_pinger`, `payload_acquired`, `payload_grasped`, `payload_retrieved`. Di kapal belum ada sumbernya; ganti dengan kamera atau sensor gripper setelah sensornya diputuskan.
2. **Node misi masih menunggu hasil referee** (`referee` di preflight `arena_runtime.py`), karena field `SIM_ORACLE_FIELDS` datang dari sana. Topic `contacts` Gazebo sudah hanya untuk referee (7 Desember).
3. **Kualifikasi mode dinamis (kapal) tidak membaca referee.** Pelintasan gate dinilai dari kamera dan pose; selesai = diam 1 s di permukaan. Hanya mode kinematik latihan (`physical=False`) yang masih memakai `qualification_passed`/`events` dari referee.
4. **Masukan dan keluaran hardware belum ada.** Pixhawk dan DWE harus mengisi `/sauvc/sensors` serta kamera. Keluaran `/sauvc/thrusters` harus diteruskan ke Pixhawk.

## Kontrak antarmuka (topic)
Masukan: `/sauvc/sensors` dan gambar kamera. Keluaran: `/sauvc/thrusters`. Di simulator keduanya terhubung ke Gazebo; di kapal ke Pixhawk dan kamera DWE.

## Aturan
1. Python murni (boleh `numpy`). Dilarang mengimpor `rclpy`, `ros_gz_interfaces`, atau `sauvc_sim`. Ini dijaga oleh `tests/test_no_simulator_imports.py`.
2. Tidak boleh ada kode referee, ground truth, atau `contacts` di sini.
3. Dimensi badan (`HULL_MIN/MAX`) ditulis tetap di `vehicle_geometry.py`. Tes simulator `test_vehicle_geometry` gagal jika mesh berubah tanpa memperbarui nilai ini.

## Menjalankan
```bash
# tes kode kapal, tanpa ROS/Gazebo
python3 -m unittest discover -s autonomy/tests -q
# simulator (ros.sh sudah menambahkan autonomy/ ke PYTHONPATH)
cd ros2_ws && bash tools/ros.sh python -m pytest -q src/sauvc_sim/test
```
Di Jetson: `export PYTHONPATH=/home/aero/AUV/autonomy:$PYTHONPATH`.
