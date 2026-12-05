# 텔레그램·대화창으로 받은 사진 (AI 가 읽지 않는다)

`이미지/원본/` 과 같다. 가공본만 쓴다.

```
python scripts/chat_image.py <슬러그> --보기            # 무엇이 잡히는지 먼저 본다
python scripts/mask_image.py <파일> --mode blur --box x,y,w,h ...   # 가릴 것을 한 번에
python scripts/chat_image.py <슬러그> --최근 5 --슬롯 1,2,3
```

`--box` 는 여러 번 쓸 수 있다. **한 번에 몰아서 돌린다** — 나눠 돌리면 JPEG 재인코딩이 반복돼 화질이 깎인다.
좌표를 다시 잡을 때는 마스킹본이 아니라 **원본에서** 다시 돌린다.
