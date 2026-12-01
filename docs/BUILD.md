# Подготовка образа v1.0.0

`v1.0.0` — версия проекта. Базовая ОС — официальный HAOS `generic-aarch64` 18.4. Сборка не компилирует HAOS или U-Boot и не записывает физический диск; она объединяет два конкретных входных файла в новый `.img`.

## Входные файлы

| Файл | Источник | SHA-256 |
|---|---|---|
| `haos_generic-aarch64-18.4.img.xz` | [Релиз HAOS 18.4](https://github.com/home-assistant/operating-system/releases/download/18.4/haos_generic-aarch64-18.4.img.xz) | `16580d8baad9eae15e6e912a044526bed885cb8037cd0d426946bc03e1c0267b` |
| `Orangepizero3_1.0.6_ubuntu_noble_server_linux6.1.31.img` | Распакованный официальный Ubuntu Noble Server 1.0.6 из [раздела загрузок Orange Pi Zero 3](https://www.orangepi.org/html/hardWare/computerAndMicrocontrollers/service-and-support/Orange-Pi-Zero-3.html) | `895ebf5aa4c937cb8421dcae6b9e37a0fee66adbfa4493630760b12b610ac9a4` |

## Что изменено

1. Из образа Orange Pi взят блок длиной **847 581 байт** со смещения **8192 байта** (LBA 16 при размере сектора 512 байт). Это SPL и FIT c `U-Boot 2024.01-orangepi`, TF-A BL31 и DTB. Ядро, разделы и файлы Ubuntu не копируются. SHA-256 блока: `e7c4224c42039d4033c78259a3f16766a82a2ba3256d1ce0c5f7c065c682b8f9`.
2. Блок записан на исходное смещение LBA 16. Чтобы не перезаписать основную GPT, массив её записей перенесён с LBA 2–33 на **LBA 1792–1823**. Заголовок остаётся на LBA 1; резервная таблица остаётся в конце образа. Первый допустимый LBA изменён на 1824, CRC заголовков пересчитаны. Защитная MBR, позиции и UUID восьми разделов HAOS не меняются; первый раздел начинается с LBA 2048.
3. В `hassos-boot/cmdline.txt` добавлены `earlycon=uart8250,mmio32,0x05000000 keep_bootcon ignore_loglevel initcall_blacklist=dw8250_platform_driver_init clk_ignore_unused`. На тестовой плате эта комбинация позволила сохранять ранний вывод и пройти этап инициализации UART. Это обходной путь: обычный драйвер UART не запускается, интерактивный вход в Linux по UART не гарантируется.
4. В `EFI/BOOT/grub.cfg` таймер увеличен до 3 секунд. Если штатный выбор не находит подходящего слота и B не отмечен рабочим, по умолчанию запускается обычный A вместо rescue. Rescue остаётся доступен вручную, логика отбора рабочих слотов сохраняется. Остальные разделы, ядро HAOS и его корневая файловая система не меняются.

Цепочка загрузки: **BootROM → SPL → U-Boot/UEFI → `EFI/BOOT/BOOTAA64.EFI` (GRUB) → ядро и корневой раздел HAOS**. SPI NOR не используется для установки и не изменяется.

## Воспроизведение

Нужен Python **3.11+**. Поместите оба файла в `artifacts/` и выполните из корня проекта:

```sh
python3 scripts/build-v1.0.0.py \
  artifacts/haos_generic-aarch64-18.4.img.xz \
  artifacts/Orangepizero3_1.0.6_ubuntu_noble_server_linux6.1.31.img \
  artifacts/orange-pi-zero-3-haos-v1.0.0.img
```

Скрипт проверяет SHA-256 обоих входов и ожидаемый SHA-256 результата. Он не перезаписывает существующий файл. Смещения FAT относятся только к этому зафиксированному образу, а не к произвольной версии HAOS.

Размер `.img`: **941 641 728 байт**. SHA-256 `.img`: `2001e6e6150c7c496c1e55c9c46a875b9cfd9f7ece0e707009e6522fa99b5ad1`.

Для упаковки релизного архива:

```sh
cd artifacts
xz -T1 -3 -k orange-pi-zero-3-haos-v1.0.0.img
shasum -a 256 orange-pi-zero-3-haos-v1.0.0.img.xz > SHA256SUMS
```

`SHA256SUMS` предназначен для проверки скачанного `.img.xz`, а не распакованного `.img`.

## Проверка на плате и пределы OTA

На Orange Pi Zero 3 (4 ГБ) проверены встроенный Ethernet, установка Core, перезагрузка хоста и обновления Core и Supervisor. Обновление HAOS `18.4 → 18.5.rc1` установилось штатно: `ha os info` показал B как `booted / good`, A как `inactive / good` с 18.4 и `version_pending: null`. После повторной перезагрузки обновлённая ОС продолжила работать.

[Хук RAUC в 18.5.rc1](https://github.com/home-assistant/operating-system/blob/18.5.rc1/buildroot-external/ota/rauc-hook) сохраняет `cmdline.txt`, но заменяет `grub.cfg` файлом из нового пакета. Загрузочный блок находится вне обновляемых разделов. Это объясняет, почему проверенный переход возможен без пересборки. Не проверены откат и последующие версии HAOS; при несовместимых изменениях ядра или загрузки плата может перестать загружаться.
