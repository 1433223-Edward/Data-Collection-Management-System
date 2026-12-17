"""Outbound integrations are opt-in. Only aggregate metrics reach the language model."""

import os, json, httpx, re


class Feishu:
    def __init__(self):
        self.mock = os.getenv("FEISHU_LIVE") != "1"
        self.base = "https://open.feishu.cn/open-apis"
        self.token = None

    def call(self, method, path, **kwargs):
        if not self.token:
            data = (
                httpx.post(
                    self.base + "/auth/v3/tenant_access_token/internal",
                    json={
                        "app_id": os.environ["FEISHU_APP_ID"],
                        "app_secret": os.environ["FEISHU_APP_SECRET"],
                    },
                    timeout=12,
                )
                .raise_for_status()
                .json()
            )
            self.token = data["tenant_access_token"]
        r = (
            httpx.request(
                method,
                self.base + path,
                headers={"Authorization": "Bearer " + self.token},
                timeout=18,
                **kwargs,
            )
            .raise_for_status()
            .json()
        )
        if r.get("code"):
            raise ValueError("飞书返回错误")
        return r["data"]

    def resolve(self, link):
        m = re.search(r"/(wiki|docx)/([a-zA-Z0-9]+)", link)
        if not m:
            raise ValueError("链接格式")
        kind, token = m.groups()
        if self.mock or kind == "docx":
            return token
        return self.call("GET", "/wiki/v2/spaces/get_node", params={"token": token})[
            "node"
        ]["obj_token"]

    def read(self, link, blocks=False):
        t = self.resolve(link)
        if self.mock:
            return [{"text": "模拟节点"}] if blocks else "模拟飞书文档 · " + t
        path = f"/docx/v1/documents/{t}"
        if not blocks:
            return self.call("GET", path + "/raw_content")["content"]
        out = []
        p = {}
        while True:
            d = self.call("GET", path + "/blocks", params=p)
            out.extend(d["items"])
            if not d.get("has_more"):
                return out
            p["page_token"] = d["page_token"]

    def logs(self, dated, start, end):
        return [(day, self.read(link)) for day, link in dated if start <= day <= end]

    def publish(self, title, body, link=""):
        if self.mock:
            return "mock://docx/preview"
        if link:
            t = self.resolve(link)
        elif os.getenv("FEISHU_SPACE"):
            space = os.environ["FEISHU_SPACE"]
            node = self.call(
                "POST",
                f"/wiki/v2/spaces/{space}/nodes",
                json=dict(
                    obj_type="docx",
                    node_type="origin",
                    title=title,
                    parent_node_token=os.getenv("FEISHU_PARENT", ""),
                ),
            )["node"]
            t = node["obj_token"]
        else:
            t = self.call("POST", "/docx/v1/documents", json={"title": title})[
                "document"
            ]["document_id"]
        path = f"/docx/v1/documents/{t}/blocks/{t}/children"
        for pos in range(0, len(body), 1800):
            self.call(
                "POST",
                path,
                json={
                    "children": [
                        {
                            "block_type": 2,
                            "text": {
                                "elements": [
                                    {"text_run": {"content": body[pos : pos + 1800]}}
                                ]
                            },
                        }
                    ]
                },
            )
        return "https://www.feishu.cn/docx/" + t

    def notify(self, text, confirmed=False):
        if not confirmed or self.mock:
            return False
        httpx.post(
            os.environ["FEISHU_WEBHOOK"],
            json={"msg_type": "text", "content": {"text": text}},
            timeout=10,
        ).raise_for_status()
        return True


def explain(metrics):
    if not os.getenv("LLM_ENDPOINT"):
        return "建议按设备复核停机记录和未审核条目，优先填补紧缺时段。"
    answer = (
        httpx.post(
            os.environ["LLM_ENDPOINT"],
            headers={"Authorization": "Bearer " + os.environ["LLM_KEY"]},
            json=dict(
                model=os.environ["LLM_MODEL"],
                messages=[
                    {
                        "role": "system",
                        "content": "仅根据汇总指标提出中文建议，禁止输出数字或补全缺失事实，标明待确认事项。",
                    },
                    {"role": "user", "content": json.dumps(metrics)},
                ],
            ),
            timeout=20,
        )
        .raise_for_status()
        .json()["choices"][0]["message"]["content"]
    )
    return (
        answer if not re.search(r"\d", answer) else "模型返回数值，已忽略。请人工分析。"
    )
