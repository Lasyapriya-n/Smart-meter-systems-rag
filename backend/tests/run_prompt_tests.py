import json
import requests
from datetime import datetime

# Load prompts
with open("test_prompts_1.json") as f:
    prompts = json.load(f)

# Flask API endpoint
FLASK_URL = "http://localhost:5500/chat"

# Log file
log_file = f"../logs/flask_prompt_test_log_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"

def run_tests():
    with open(log_file, "w") as log:
        for i, test in enumerate(prompts, 1):
            prompt = test["prompt"]
            description = test["description"]
            target_tables = test["target_tables"]

            log.write(f"\n--- Test {i} ---\n")
            log.write(f"Description: {description}\n")
            log.write(f"Prompt: {prompt}\n")
            log.write(f"Expected Tables: {', '.join(target_tables)}\n")

            try:
                # Send POST request to Flask API
                response = requests.post(FLASK_URL, json={"message": prompt})
                response.raise_for_status()
                data = response.json()

                final_answer = data.get("answer", "")
                sql_executed = data.get("sql_executed", "")
                raw_result = data.get("raw", "")

                log.write(f"Answer:\n{final_answer}\n")
                if sql_executed:
                    log.write(f"SQL Executed:\n{sql_executed}\n")
                if raw_result:
                    log.write(f"Raw Result:\n{json.dumps(raw_result, indent=2)}\n")
                log.write("-" * 50 + "\n")

            except Exception as e:
                log.write(f"Error: {e}\n")
                log.write("-" * 50 + "\n")

    print(f"All tests completed. Log saved to: {log_file}")

if __name__ == "__main__":
    run_tests()