import re
import numpy as np
from datetime import datetime

def process_receipt_image(image_path):
    """
    Extracts text from a receipt image and tries to parse amount, date, and description.
    """
    try:
        import cv2
        import pytesseract
        
        # Windows users might need to specify the tesseract executable path
        pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'

        # Read the image
        img = cv2.imread(image_path)
        if img is None:
            return None, "Error loading image"

        # Preprocessing to improve OCR accuracy
        gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        
        # Denoising
        denoised = cv2.fastNlMeansDenoising(gray, h=10)
        
        # Adaptive thresholding
        thresh = cv2.adaptiveThreshold(denoised, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)
        
        # OCR Extraction - TRY PSM 6 (uniform block)
        custom_config = r'--oem 3 --psm 6'
        raw_text = pytesseract.image_to_string(thresh, config=custom_config)
        
        # Fallback to PSM 11 (sparse text) if no text found or text is very short
        if len(raw_text.strip()) < 10:
            custom_config_sparse = r'--oem 3 --psm 11'
            raw_text = pytesseract.image_to_string(thresh, config=custom_config_sparse)
            
        # Second fallback to original grayscale if still no text
        if not raw_text.strip():
            raw_text = pytesseract.image_to_string(gray)
            
        return parse_receipt_text(raw_text)

    except Exception as e:
        return None, f"OCR Processing failed: {str(e)}"

def parse_receipt_text(text):
    """
    Extracts useful data from OCR text.
    """
    data = {
        'amount': 0.0,
        'date': None,
        'description': 'OCR Extracted Expense'
    }
    
    # print(f"DEBUG: Processing OCR Text:\n{text}") # Disabled to avoid Unicode errors on some Windows consoles
    
    lines = text.split('\n')
    cleaned_lines = [line.strip() for line in lines if line.strip()]
    
    # 1. Extract Amount
    # Heuristic: Find lines with 'total', 'bill', 'amount', 'net', 'payable', 'incl'
    total_keywords = ['total', 'bill', 'amount', 'net', 'payable', 'incl', 'amt', 'grand', 'sum', 'due', 'balance']
    amounts = []
    
    # Pattern for numbers that look like prices (e.g., 10.00, 500, 1,000.50, 50-00)
    # Allows for optional currency prefix and either . or , as decimal separator (1 or 2 digits)
    price_pattern = re.compile(r'(?:Rs\.?|INR|₹|\$|£|€)?\s*(\d+(?:[,\s]\d{3})*(?:[.,]\d{1,2})?)(?!\d)')
    
    # First search for lines with total-related keywords
    for line in cleaned_lines:
        line_lower = line.lower()
        if any(kw in line_lower for kw in total_keywords):
            matches = price_pattern.findall(line)
            for m in matches:
                try:
                    val = float(m.replace(',', '').replace(' ', '').replace('-', '.'))
                    amounts.append(val)
                except: continue

    # If keyword search didn't yield results, search all lines
    if not amounts:
        for line in cleaned_lines:
            matches = price_pattern.findall(line)
            for m in matches:
                try:
                    # Basic cleaning
                    m_cleaned = m.replace(',', '').replace(' ', '')
                    if '.' in m_cleaned or (len(m_cleaned) > 0 and float(m_cleaned) < 100000): # Sanity check for large numbers
                         val = float(m_cleaned)
                         # Filter out common false positives like years
                         if val not in [2023, 2024, 2025, 2026]:
                            amounts.append(val)
                except: continue
                
    if amounts:
        # The largest amount in a receipt is almost always the Grand Total
        data['amount'] = max(amounts)
        print(f"DEBUG: Found amounts {amounts}, selected {data['amount']}")
        
    # 2. Extract Date
    # Extended patterns: YYYY-MM-DD, DD/MM/YYYY, MM/DD/YYYY, DD-MM-YY, etc.
    date_patterns = [
        r'(\d{4}[-/]\d{1,2}[-/]\d{1,2})', # YYYY-MM-DD
        r'(\d{1,2}[-/]\d{1,2}[-/]\d{2,4})', # DD/MM/YYYY or MM/DD/YYYY
        r'(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{2,4})', # 01 Jan 2024
    ]
    
    found_date = False
    for pattern in date_patterns:
        for line in cleaned_lines:
            match = re.search(pattern, line, re.IGNORECASE)
            if match:
                date_str = match.group(1)
                for fmt in ('%Y-%m-%d', '%d/%m/%Y', '%m/%d/%Y', '%d-%m-%Y', '%Y/%m/%d', '%d %b %Y', '%d %B %Y', '%d/%m/%y'):
                    try:
                        data['date'] = datetime.strptime(date_str.replace('-', '/'), fmt.replace('-', '/')).date()
                        found_date = True
                        print(f"DEBUG: Successfully parsed date '{date_str}' with format '{fmt}'")
                        break
                    except ValueError:
                        continue
            if found_date: break
        if found_date: break
                
    # 3. Extract Description
    # Usually store name is in the first few lines
    words_collected = []
    for line in cleaned_lines[:3]: # Store name is often very early
        # Exclude lines that are mostly symbols or numbers
        if len(re.findall(r'[a-zA-Z]', line)) > 3:
            words_collected.append(line)
            
    if words_collected:
        data['description'] = " ".join(words_collected)[:100]
        
    return data, None
