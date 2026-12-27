# 제3자 출처

- 기능 비교 자료로 [chanmuzi/naver-mail-mcp](https://github.com/chanmuzi/naver-mail-mcp/tree/776208dbfef009a454b3315b6421365d6d003469)를 참고했다. 해당 소스를 배포본에 포함하지 않는다.
- Linux 저장소 확인은 [GNOME Keyring 46.2의 바이너리 형식](https://github.com/GNOME/gnome-keyring/blob/46.2/pkcs11/secret-store/gkm-secret-binary.c)을 참조한다.
- 설치 시 별도로 받는 직접 의존성은 [MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk),
  [IMAPClient](https://github.com/mjs/imapclient), [keyring](https://github.com/jaraco/keyring),
  [SecretStorage](https://github.com/mitya57/secretstorage), [Jeepney](https://gitlab.com/takluyver/jeepney),
  [pywin32](https://github.com/mhammond/pywin32), [Pydantic](https://github.com/pydantic/pydantic),
  [Pydantic Settings](https://github.com/pydantic/pydantic-settings)이다.
  각 패키지에는 자체 라이선스가 적용된다. 설치한 버전의 배포 메타데이터와 동봉된 고지를 확인한다.
