"""Optional acceptance check with a real broker, running worker and public provider."""
import json
import os
import time
from urllib.request import Request, urlopen

base = os.getenv("BREEZY_URL", "http://127.0.0.1:8002")
request = Request(base + "/api/plans", data=b'{"city":"Irvine","preference":"driest"}',
                  headers={"Content-Type": "application/json"})
with urlopen(request, timeout=10) as response:
    item = json.load(response)
    assert response.status == 202 and item["status"] == "queued"
    location = response.headers["Location"]
    print(response.status, item["status"], location)
for _ in range(60):
    time.sleep(1)
    with urlopen(base + location, timeout=8) as response:
        result = json.load(response)
    if result["status"] != "queued":
        assert result["id"] == item["id"] and result["day"] == item["day"]
        assert result["status"] == "completed", result.get("error")
        assert [h["hour"] for h in result["hours"]] == list(range(8, 18))
        print("PASS", result["status"], result["city"], result["day"],
              "local start", result["start"], "forecast hours", len(result["hours"]))
        break
else:
    raise TimeoutError("Job is still queued. Check worker and broker logs.")
