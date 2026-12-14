import os
import openpyxl

FILE_NAME = "qa_database.xlsx"


def init_excel(file_path):
    """Creates the Excel file with headers if it does not exist."""
    if not os.path.exists(file_path):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Q&A"
        ws.append(["No.", "Question", "Answer", "Category"])
        wb.save(file_path)


def add_qa(file_path, question, answer, category):
    init_excel(file_path)
    wb = openpyxl.load_workbook(file_path)
    ws = wb.active

    # Clean inputs
    q_clean = question.strip()
    a_clean = answer.strip()
    c_clean = category.strip()

    last_no = 0

    # Iterate through existing rows (skipping header row 1)
    for row in ws.iter_rows(min_row=2, values_only=True):
        existing_no, existing_q, existing_a, _ = row

        if isinstance(existing_no, int):
            last_no = max(last_no, existing_no)

        # Check for duplicate Question & Answer (case-insensitive)
        if (existing_q and str(existing_q).strip().lower() == q_clean.lower() and
                existing_a and str(existing_a).strip().lower() == a_clean.lower()):
            print(f"\n[REJECTED] Duplicate entry found at Row #{existing_no}.")
            print(f"Last valid number in file is still: #{last_no}")
            return

    # Append new entry with incremented number
    new_no = last_no + 1
    ws.append([new_no, q_clean, a_clean, c_clean])
    wb.save(file_path)

    print(f"\n[SUCCESS] Added entry! Last number added: #{new_no}")


if __name__ == "__main__":
    print("--- Q&A Excel Manager ---")
    while True:
        q = input("\nEnter Question (or type 'exit' to quit): ")
        if q.strip().lower() == 'exit':
            break
        a = input("Enter Answer: ")
        c = input("Enter Category: ")

        add_qa(FILE_NAME, q, a, c)