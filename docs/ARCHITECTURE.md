# 아키텍처

## 실제 소스에서 확인한 구성

| 모듈 | 책임 |
|---|---|
| dashboard.py | 로컬 HTTP 관리자 화면, 작업 시작, 계정 설정, 상태 확인 |
| studio_engine.py | 업로드·제출 모드, 배치 처리, 잠금, 기록 및 폴더 이동 |
| main.py | 공통 경로 설정, 이미지 검수, 기존 브라우저 보조 함수 |
| state_manager.py | SHA-256 자산 등록과 SQLite 영속 상태 |
| upload_engine.py | 업로드 흐름과 제출 예정 항목 확인 |
| submit_engine.py | 파일별 제출, 심사 대기 확인, 결과 불명확 시 UNKNOWN |
| safety_153.py | 과거 완료 이력 통합, 키워드 검수, 제출 가능 수량 확인 |
| safety_16.py | 전체 목록 수량·파일명 대조, 중복·경로 검증, 복구·예외 처리 보강 |
| alerts.py | 실패 단계 기록, 동일 단계 3회 실패 시 일시 중지 로직 |

`studio_engine`이 v1.5.3 설치 함수를 실행한 뒤 v1.6 설치 함수로 일부 동작을 교체해요. 따라서 파일 이름이나 관리자 화면 표시만으로 버전을 판단하지 않고 실제 연결부를 확인했어요. v1.6이 run 함수를 재정의하므로 alerts의 모든 분기가 최종 경로에서 실행된다고 단정하지 않아요.

## 상태와 안전장치

```mermaid
stateDiagram-v2
    [*] --> READY
    READY --> UPLOADING
    UPLOADING --> UPLOADED: 제출 예정 목록 확인
    UPLOADED --> AI_CHECKED
    AI_CHECKED --> SUBMITTING
    SUBMITTING --> SUBMITTED: 심사 대기 목록 확인
    UPLOADING --> UNKNOWN: 결과 미확인
    SUBMITTING --> UNKNOWN: 결과 미확인
    UNKNOWN --> READY: 별도 복구 근거와 목록 대조 필요
    SUBMITTED --> APPROVED: 과거 승인 폴더 이력 통합
```

APPROVED는 자동 심사 승인 기능을 의미하지 않아요. 로컬 승인 폴더의 기존 기록을 통합하는 상태예요. UNKNOWN에서 READY 복구는 정해진 복구 파일·자산 해시·실제 목록 부재를 확인하는 제한된 경로예요.

이미지는 PNG 여부, 최소 변 길이 700px, 투명 픽셀 존재, 빈 이미지 여부, 파일 변경 여부를 검사해요. 투명 픽셀 검사는 정교한 누끼 품질 검수와는 달라요. Excel은 파일명 대응, 제목·키워드, Premium·PNG element 유형과 키워드 8개 규칙을 확인해요.

## 공개본 경계

실제 엔진 사본은 코드 리뷰용이에요. main·studio_engine·dashboard의 최상단 실행 차단과 계정 어댑터 교체가 공개본 변경 사항이에요. state_manager 공개 사본은 SQLite 연결의 트랜잭션 종료 후 close를 추가했어요. 원본의 연결 컨텍스트는 트랜잭션만 종료하므로 Windows에서 임시 DB 정리가 실패했어요. 또 확정된 제출(SUBMITTED·APPROVED)이 이전·불명확 상태로 되돌아가는 update를 거부하는 보호를 추가했고, 복구용 `force=True`는 허용해요. 이 수정은 공개 사본에만 적용했어요. 운영 설정을 가져오거나 운영 엔진을 import하지 않아요. 데모는 공개 사본의 state_manager만 불러오고 DB 경로를 임시 폴더로 바꿔요.
