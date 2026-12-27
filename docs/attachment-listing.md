# 메일 내 첨부파일 목록

검색 결과의 계정, 메일함, UIDVALIDITY, UID를 확인하고 읽기 전용으로 선택한 메일함에서
같은 UID의 `BODY.PEEK[HEADER.FIELDS (SUBJECT FROM TO DATE MESSAGE-ID)]<0.32768>`와
`BODYSTRUCTURE`를 함께 조회한다. 헤더 지문도 다시 비교한다. 본문 1 MiB 제한과
별개이며 파일 데이터나 외부 주소를 요청하지 않는다.

- 중첩 multipart의 자식 번호는 본문을 포함해 1부터 센다. 예를 들어 첫 부분이
  multipart/related이면 그 안의 두 번째 이미지는 `1.2`다. 단일 부분은 `1`이다.
  첨부 메시지(message/rfc822)와 첨부로 지정된 하위 multipart는 각각 한 파일로
  선택한다. 하위 multipart의 크기는 미확인이다. 최상위 multipart 자체가 첨부로
  표시되면 첫 번째 자식과 혼동하지 않도록 오류로 처리한다.
- 이름이나 attachment 표시가 없는 일반 텍스트 계열은 본문으로 본다.
  message/external-body는 제외한다. 이미지에 inline 표시나 Content-ID가 있고
  attachment 표시가 없으면 `inline_image`가 참이다. 화면에 실제 표시되는지는 검사하지 않는다.
- 파일명은 disposition의 filename을 우선하고 유형 매개변수 name을 보조로 쓴다.
  손상된 이름은 null로 두며 이름 해석이나 전달 인코딩에 문제가 있으면
  `decoding_warning`으로 알린다. 실제 파일 내용의 인코딩은 검사하지 않는다.
- 서버의 전송 크기는 7bit, 8bit, binary에서만 파일 바이트 수로 사용한다.
  base64, quoted-printable, 알 수 없는 인코딩이나 크기는 null이다.
  구조가 불완전해 식별할 수 없으면 빈 목록 대신 오류를 반환한다.
- `attachment_ref`는 메시지 참조와 MIME 부분 번호, 해당 부분 구조의 지문이다.
  매번 목록을 다시 구성해 일치하는 항목만 선택한다. 파일 내용의 동일성은 보장하지 않는다.

## 재현 범위

`uv run --locked pytest -q tests/test_mcp.py`로 합성 IMAP 응답을 IMAPClient 3.0.1
파서에 통과시킨다. UIDVALIDITY 0, UID 재사용, 잘린 원문과 3 MB 파일, 중첩 이미지,
서로 다른 인코딩의 같은 한글 이름, 외부 주소와 손상된 구조를 재현한다.
가짜 서버는 읽기 전용 선택과 PEEK 요청을 검사한다.

실제 네이버의 부분 조회 응답, 파일명과 대용량 첨부의 표현, 실제 미읽음 보존은
확인하지 않았다. 네이버 대용량 첨부를 특정 MIME 유형이나 URL 형식으로 추정하지 않는다.
