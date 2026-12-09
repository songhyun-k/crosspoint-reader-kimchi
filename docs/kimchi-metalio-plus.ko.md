# Metalio E-Ink 4 Plus — Kimchi 개발 포트

[English](kimchi-metalio-plus.md)

대상은 ESP32-S31, 16 MiB flash/PSRAM, 1216×684 병렬 패널(세로 684×1216)의 **Plus**다. ESP32-S3 일반형 `metalio_eink4`와 이미지·부트로더를 교환할 수 없다. Plus는 개발 전용 타깃이다. 정식·RC·OTA 배포판이나 공식 설치 도구는 없다.

## 가져온 부분과 유지한 부분

| 출처 | 채택 범위 |
|---|---|
| [CrossPoint PR #4277, `e3eacce0`](https://github.com/crosspoint-reader/crosspoint-reader/tree/e3eacce0f7f233b98527571186377d110f65e010) | S31 빌드 환경, **SDMMC 4-bit / 호스트 최대 40 MHz**, EPDiy 비동기 갱신·FT6336U·전원키/베젤·전면등·진동, BLE 메모리 정책, USB MSC, 고해상도 UI/아이콘과 표시 경로. [FreeInk SDK `1e05908c`](https://github.com/Free-Ink/freeink-sdk/tree/1e05908c6ca37d4d2e00d7c656dcd8dccdcdf56d), EPDiy `8570fdd2`. 다른 보드의 PlatformIO 플랫폼/릴리스 채널은 변경하지 않는다. |
| [CrossMux Plus Nightly `27d54817`](https://github.com/0x1abin/crossmux/blob/27d54817cd7c0ba4f6b87d034477727e82235f40/docs/engineering/metalio-eink4-plus.md) 및 [그 SDK `c77ef90d`](https://github.com/0x1abin/freeink-sdk/tree/c77ef90da4ffaa5e5ce35a238e572cc023260d5e) | 따뜻한색·찬색 전면등 채널의 10-bit PWM은 각각 **102/1023 이하**로 제한하고 낮은 밝기와 온도 혼합을 유지한다. 확장 칩 입력을 읽지 못하면 그 IRQ로 깊은 절전을 시작하지 않는다. S31의 C 표준 플래그는 C에만 적용한다. |
| Kimchi | 한국어·영어 UI, Pretendard 계열 UI 2,350자, KoPub 바탕 본문 14pt·한글 11,172자, 글자 단위 양끝정렬, 북마크·진도·발췌·OTA 보드 식별을 유지한다. 설치된 기기의 설정이나 SD를 변환하는 마이그레이션은 없다. RickyOS 외형, PDF, 스토어·앱은 이 보드 포트에 포함하지 않는다. |

`platformio.ini`는 Plus에서만 BoardConfig·SDCardManager·FrontlightManager를 `file://`로 설치한다. `scripts/patch_metalio_plus.py`가 **현재 환경의 `.pio/libdeps/` 사본**만 조정한다. 이전 1-bit/20 MHz 빌드가 만든 사본 두 개는 해시가 정확히 일치할 때 자동 갱신한다. 원본 SDK가 달라졌거나 심볼릭 링크·그 밖의 수정된 사본을 만나면 빌드를 중단한다. Git 서브모듈을 수정하거나 CrossMux의 다른 회색조 버퍼 형식을 섞지 않는다.

`scripts/patch_freeink_display.py`는 두 경우에만 빌드 디렉터리의 드라이버 사본을 컴파일한다. Plus는 리더의 흑백 팝업과 야간 모드가 꺼진 회색조 키보드에서 업스트림 EPDiy 워커(스택 4 KiB)를 사용한다. 일반 EPUB 페이지 넘김은 동기식이다. 제출부터 패널 작업 완료까지 S31의 정상 클럭 320 MHz를 유지한다. 클럭을 복원할 수 없으면 낮은 속도로 스캔하지 않고 다음 프레임의 전체 갱신을 요청한다. 제출 후 패널 구동이 실패하면 워커가 같은 프레임을 한 번 전체 갱신하고, 그것도 실패하면 다음 프레임을 전체 갱신하도록 표시한다. 다음 제출·재동기화·패널 절전은 이전 갱신의 완료 신호를 받은 뒤 진행한다. 10초가 지나도 한 번 경고하고 계속 기다리므로, 워커가 영구 정지하면 화면과 패널 절전이 멈출 수 있다. 워커를 만들지 못하면 동기 갱신을 사용하고 키보드 회색조 제출이 실패하면 동기 흑백 갱신으로 돌아간다. 다른 보드에서는 기존 Kimchi SDK `6313ce65`의 UC 패널 전압 보정(낮은 측정값·늦게 들어오는 BUSY)을 보존한다. 일반형 Metalio·EEGO도 배율 1.0을 유지한다. 기존 2비트 EPUB 표지는 정상 캐시로 사용하고, 선택적인 16단계 절전 표지를 만들기 위해 기존 캐시를 지우지 않는다.

Kimchi UI 역할은 같은 폰트 ID를 사용한다. Plus에서만 단일 10pt 원본을 15pt 물리 크기로 등록하며 SD UI 글꼴을 쓰다가 복원해도 같은 내장 얼굴을 사용한다. 현 글꼴에서 지표 55,616 B와 비트맵·준비 표시 523,436 B를 PSRAM에 한 번 예약하고 글리프를 처음 그릴 때만 확대한다. 초기 예약이 실패하면 내부 RAM을 소비하지 않고 기존 10pt 얼굴을 사용한다. KoPub 본문 크기는 14pt 그대로다. XTC 페이지는 물리 픽셀, 메뉴와 터치는 논리 좌표로 처리한다. 한 작업의 물리 픽셀 그리기가 다른 작업의 레이아웃 단위를 바꾸지 않아야 한다.

## 소프트웨어 검증

고정된 SDK 및 하위 모듈이 필요하다. 일반 빌드와 툴체인 캐시를 분리하고 PlatformIO Core 6.2 이상으로 **빌드만** 실행한다.

```sh
git submodule update --init --recursive
PLATFORMIO_CORE_DIR="$HOME/.cache/kimchi-pio-s31" PLATFORMIO_BUILD_DIR="$PWD/.pio/build-s31" pio run -e metalio_eink4_plus
python3 test/test_metalio_plus_policy.py
```

보드 태그는 `metalio_eink4_plus`, 칩 ID는 `32`다. 앱 이미지 파일 길이가 **각각 0x640000 B인 두 슬롯**에 모두 들어가는지, ESP 이미지 검사와 단일 보드 태그를 확인한다. CI의 개발 아티팩트 규칙은 `firmware-metalio_eink4_plus.bin`이다. 테스트의 가상 OTA 자산은 실제 배포 자산이 아니다.

## 실기 확인 기록

2026-12-09, RickyOS Plus 1.3.1을 사용하던 Metalio E-Ink 4 Plus 한 대(ESP32-S31 rev 0.0, 플래시 16 MiB)에 Kimchi를 설치했다. 기기에서 부트로더·기존 파티션표·부팅 슬롯 선택 데이터·앱의 해시가 모두 일치했다. 파티션표는 확인만 하고 다시 쓰지 않았다. 재부팅 로그에서 보드명 `metalio_eink4_plus`, SD 카드 마운트, 화면·폰트 초기화, 첫 전체 화면 갱신 성공(`result=0x0`)을 확인했다. 사용자는 기본 동작이 정상이라고 확인했다.

- 설치한 앱: `2.1.0-kimchi.0-dev-feat/plus-bringup-a08129e3` (6,333,360바이트).
- 앱 SHA-256: `012da04dde15e333d6b0e43a5b52a32c95c59cc396f37c948f8fcc7c2647d05c`. 버전 끝의 값은 포팅의 기준 커밋이다. 위 해시는 실기에 설치한 바이너리의 값이며, 이후 빌드의 해시가 아니다.

## 남은 실기 점검

이번 부팅만으로 USB 파일 왕복 무결성, 절전·깨우기, 카드가 실제로 협상한 클럭이나 지속 전송 속도까지 확인한 것은 아니다.

- 기기 리비전과 패널을 확인하고, **기기에서 읽어 보관한 전체 flash**와 숨김 디렉터리를 포함한 SD 백업을 따로 확보한다. RickyOS 배포용 `full.bin`은 이 기기 백업이 아니다. 파티션표가 일치해도 다른 펌웨어의 부트로더와 혼용하지 않는다. SDK 문서는 앱과 부트로더의 ESP-IDF 조합이 패널 구동에 영향을 준다고 명시한다.
- 원래 SD 대신 복제 카드로 한국어 파일명·본문과 네 방향 메뉴/터치를 확인한다. 책갈피·발췌를 남기고 재부팅·재조판 뒤 같은 문단으로 돌아오는지, SD 글꼴을 선택·해제했을 때 UI 크기가 유지되는지 본다.
- 40 MHz는 호스트 상한이지 실측 속도가 아니다. CrossMux에는 같은 기종의 4-bit 쓰기 실패 보고가 있다. 복제 SD에 USB MSC로 같은 파일을 반복해 쓰고, 안전 제거·재부팅 뒤 원본과 SHA-256을 비교한다. 일반 페이지 넘김은 별도로 확인한다. 야간 모드를 끄고 회색조 키보드에서 연속 입력 중 절전을 요청한다. 리더의 흑백 옵션 팝업 동작은 별도로 확인한다. 팝업을 조작하면 3초 유휴 타이머가 초기화된다. 클럭 검사는 계측 가능한 기기에서 Wi-Fi를 끄고, 스캔 진행 중임을 확인한 뒤 정상 유휴 절전 요청을 낸다. 요청·스캔 완료·CPU 클럭을 함께 기록해 완료 전에 80 MHz로 내려가지 않는지 확인한다. 요청과 스캔이 겹친 기록이 없다면 미검증이다. 해시 불일치, 화면 중첩 또는 갱신 정지가 보이면 중단한다. SD 저장이 실패했을 때는 정상 절전으로 오인하거나 바로 전원을 끄지 않는다.
- 세로·역세로 684×1216, 가로 두 방향 1216×684 BMP 스크린샷에 네 모서리가 모두 담기는지도 확인한다.
- 전면등 최저·최고, 냉/온 양 끝과 중앙, BLE 리모컨과 Wi-Fi 전환, 종료와 전원키 재기동을 개별 확인한다. 호스트 PWM 값은 실측 광량·발열이 아니다. 잔상·누락 입력·SD 오류·무응답 깨우기 중 하나라도 있으면 정식/RC 후보로 승격하지 않는다.
