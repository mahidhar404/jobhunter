import inspect

from transformers.modeling_utils import PreTrainedModel

src = inspect.getsource(PreTrainedModel.from_pretrained)
idx = 0
count = 0
while True:
    nxt = src.find("kernel", idx)
    if nxt < 0 or count > 8:
        break
    print("---", nxt)
    print(src[max(0, nxt - 180) : nxt + 220])
    idx = nxt + 6
    count += 1
