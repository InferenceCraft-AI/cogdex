#!/usr/bin/env python3
"""Write labeled mock household documents into the Cogdex sync folder.

Files go to ~/Documents/Cogdex_Sync/Mock_Library/ by default. Each file starts
with a LABEL line so you can see the kind in answers and in Finder. All people
and numbers are fictional.
"""

from __future__ import annotations

import argparse
from pathlib import Path

HOME = Path.home()
DEFAULT_OUT = HOME / "Documents" / "Cogdex_Sync" / "Mock_Library"

# Fictional cast — not the user's real household.
# Includes near-names (Nathan / Natalie) so clarify / unknown-name paths can be tested.
PEOPLE = {
    "maya": ("Maya Elena Rivera", "Maya", "Rivera", "1988-05-02"),
    "sam": ("Sam Luis Rivera", "Sam", "Rivera", "1986-11-19"),
    "ava": ("Ava Grace Rivera", "Ava", "Rivera", "2019-04-22"),
    "leo": ("Leo James Rivera", "Leo", "Rivera", "1991-07-15"),
    "priya": ("Priya Nair", "Priya", "Nair", "1984-09-11"),
    "jordan": ("Jordan Blake Chen", "Jordan", "Chen", "1993-01-28"),
    "nathan": ("Nathan Cole Rivera", "Nathan", "Rivera", "1995-03-08"),
    "natalie": ("Natalie Kim Ortega", "Natalie", "Ortega", "1990-12-01"),
}


def doc(label: str, kind: str, body: str) -> tuple[str, str, str]:
    """Return (filename_stem, label, full text)."""
    text = (
        f"LABEL: {label}\n"
        f"KIND: {kind}\n"
        f"NOTE: Fictional mock document for Cogdex testing. Not a real record.\n\n"
        f"{body.strip()}\n"
    )
    stem = label.replace(" ", "_").replace("/", "-")
    return stem, label, text


def build() -> list[tuple[str, str, str]]:
    maya, sam, ava, leo, priya, jordan, nathan, natalie = (
        PEOPLE["maya"],
        PEOPLE["sam"],
        PEOPLE["ava"],
        PEOPLE["leo"],
        PEOPLE["priya"],
        PEOPLE["jordan"],
        PEOPLE["nathan"],
        PEOPLE["natalie"],
    )
    addr = "418 Juniper Lane, Austin, TX 78704"
    leo_addr = "512 Salado Street Apt 4B, Austin, TX 78702"
    out: list[tuple[str, str, str]] = []

    def add(label: str, kind: str, body: str) -> None:
        out.append(doc(label, kind, body))

    # --- Identity / travel (1-15) ---
    add(
        "01 Passport Maya",
        "passport",
        f"PASSPORT DETAILS\nFull name: {maya[0].upper()}\nSurname: {maya[2].upper()}\n"
        f"Given names: {maya[1].upper()}\nPassport number: A47291836\nNationality: USA\n"
        f"Sex: F\nDate of birth: {maya[3]}\nDate of expiry: 2027-03-14\n"
        f"Place of birth: Oregon, U.S.A.\nDate of issue: 2017-03-15",
    )
    add(
        "02 Passport Sam",
        "passport",
        f"PASSPORT DETAILS\nFull name: {sam[0].upper()}\nSurname: {sam[2].upper()}\n"
        f"Given names: {sam[1].upper()}\nPassport number: B63018427\nNationality: USA\n"
        f"Sex: M\nDate of birth: {sam[3]}\nDate of expiry: 2030-05-17\n"
        f"Date of issue: 2020-05-18",
    )
    add(
        "03 Passport Ava",
        "passport",
        f"PASSPORT DETAILS\nFull name: {ava[0].upper()}\nSurname: {ava[2].upper()}\n"
        f"Given names: AVA GRACE\nPassport number: C90215573\nNationality: USA\n"
        f"Sex: F\nDate of birth: {ava[3]}\nDate of expiry: 2029-04-22\n"
        f"Place of birth: Riverside General Hospital, Austin, TX",
    )
    add(
        "04 Passport Leo",
        "passport",
        f"PASSPORT DETAILS\nFull name: {leo[0].upper()}\nPassport number: D88110244\n"
        f"Date of birth: {leo[3]}\nDate of expiry: 2028-07-15\nNationality: USA",
    )
    add(
        "05 Drivers Licence Leo",
        "drivers_licence",
        f"TEXAS DRIVER LICENSE\nName: {leo[0]}\nLicence number: 41827365\n"
        f"Date of birth: 15 JUL 1991\nExpires: 02 JUN 2027\nClass: C\nAddress: {addr}",
    )
    add(
        "06 Drivers Licence Maya",
        "drivers_licence",
        f"TEXAS DRIVER LICENSE\nName: {maya[0]}\nLicence number: 55291803\n"
        f"Date of birth: 02 MAY 1988\nExpires: 02 MAY 2028\nClass: C",
    )
    add(
        "07 H1B Visa Leo",
        "visa",
        f"H-1B VISA\nGiven Name: LEO\nSurname: RIVERA\nControl number: 20251345678901\n"
        f"Receipt number: WAC2590123456\nBirth Date: 15JUL1991\n"
        f"Valid from: 01 OCT 2025\nValid until: 30 SEP 2028",
    )
    add(
        "08 Tourist Visa Priya",
        "visa",
        f"B1/B2 VISA\nFull name: {priya[0]}\nVisa number: 202498877665\n"
        f"Date of birth: {priya[3]}\nExpires: 2027-09-11\nEntries: Multiple",
    )
    add(
        "09 Birth Certificate Ava",
        "birth_certificate",
        f"CERTIFICATE OF LIVE BIRTH\nChild: {ava[0]}\nDate of birth: 22 April 2019\n"
        f"Time: 7:42\nPlace: Riverside General Hospital, Austin, TX\n"
        f"Mother: {maya[0]}\nFather: {sam[0]}\nCertificate number: BC-2019-44182",
    )
    add(
        "10 Birth Certificate Sam",
        "birth_certificate",
        f"CERTIFICATE OF LIVE BIRTH\nChild: {sam[0]}\nDate of birth: 19 November 1986\n"
        f"Place: San Antonio, TX\nCertificate number: BC-1986-11820",
    )
    add(
        "11 Marriage Certificate",
        "marriage_certificate",
        f"MARRIAGE CERTIFICATE\nParties: {maya[0]} and {sam[0]}\n"
        f"Solemnized: 14 June 2018\nCertificate number: MC-2018-22941\n"
        f"County: Travis County, Texas",
    )
    add(
        "12 Social Security Card Maya",
        "ssn_card",
        f"SOCIAL SECURITY\nName: {maya[0]}\nNumber: ***-**-4418\n"
        f"(Mock card; full SSN intentionally masked.)",
    )
    add(
        "13 Green Card Jordan",
        "permanent_resident_card",
        f"PERMANENT RESIDENT CARD\nName: {jordan[0]}\nUSCIS: A098765432\n"
        f"Card number: MSC2190012345\nExpires: 2031-01-28\nCategory: IR6",
    )
    add(
        "14 State ID Sam",
        "state_id",
        f"TEXAS IDENTIFICATION CARD\nName: {sam[0]}\nID number: 77029184\n"
        f"Date of birth: {sam[3]}\nExpires: 19 NOV 2029",
    )
    add(
        "15 Travel Itinerary Europe 2026",
        "travel_itinerary",
        f"TRIP ITINERARY\nTravelers: {maya[1]}, {sam[1]}, {ava[1]}\n"
        f"Outbound: 12 Jun 2026 AUS → CDG AA 38\nReturn: 28 Jun 2026 CDG → AUS AA 39\n"
        f"Confirmation: KX9MPL",
    )

    # --- Insurance (16-28) ---
    add(
        "16 Health Insurance Card",
        "health_insurance",
        f"NORTHSTAR HEALTH\nMember: {maya[0]}\nMember ID: NSH448812093\n"
        f"Group number: 77120\nRx BIN: 610014\nPlan: PPO Family\n"
        f"Effective: 01 Jan 2026",
    )
    add(
        "17 Dental Insurance Card",
        "dental_insurance",
        f"BRIGHTSMILE DENTAL\nSubscriber: {sam[0]}\nMember ID: DS-882104\n"
        f"Group: 44021\nPlan: Family Dental Plus",
    )
    add(
        "18 Vision Insurance Card",
        "vision_insurance",
        f"CLEARVIEW VISION\nMember: {maya[0]}\nMember ID: CV-551902\n"
        f"Group: 33018\nExam copay: $10",
    )
    add(
        "19 Car Insurance Card",
        "auto_insurance",
        f"HARBOR AUTO\nPolicy: HA-5521-0098\nNamed insured: {sam[0]}\n"
        f"VIN: 7FARW2H91KE012345\nLiability: 100/300/100\n"
        f"Period: 01 Aug 2026 to 01 Feb 2027\nDeductible: $500",
    )
    add(
        "20 Home Insurance Declarations",
        "home_insurance",
        f"LAKESIDE MUTUAL — HOMEOWNERS\nPolicy: LM-HO3-778201\n"
        f"Insured: {maya[0]} and {sam[0]}\nDwelling: $420,000\n"
        f"Deductible: $2,500\nPeriod to: 2027-08-01\nAddress: {addr}",
    )
    add(
        "21 Life Insurance Maya",
        "life_insurance",
        f"RIVER BEND LIFE\nInsured: {maya[0]}\nPolicy: LB-220918\n"
        f"Face amount: $500,000\nBeneficiary: {sam[0]}\nPremium: $42.00 monthly",
    )
    add(
        "22 Umbrella Policy",
        "umbrella_insurance",
        f"LAKESIDE UMBRELLA\nPolicy: LM-UMB-99102\nLimit: $1,000,000\n"
        f"Named insured: {sam[0]}\nRenews: 01 Aug 2027",
    )
    add(
        "23 Pet Insurance Mango",
        "pet_insurance",
        f"PAWSHIELD\nPet: Mango (dog)\nPolicy: PS-44821\n"
        f"Owner: {ava[1]} Rivera household\nDeductible: $250\nRenews: 2027-03-01",
    )
    add(
        "24 Disability Insurance Sam",
        "disability_insurance",
        f"WORKSAFE DISABILITY\nInsured: {sam[0]}\nPolicy: WD-11820\n"
        f"Monthly benefit: $3,200\nElimination period: 90 days",
    )
    add(
        "25 Renters Insurance Leo",
        "renters_insurance",
        f"HARBOR RENTERS\nPolicy: HR-33019\nInsured: {leo[0]}\n"
        f"Personal property: $25,000\nAddress: 512 Salado Street Apt 4B",
    )
    add(
        "26 Travel Insurance Europe",
        "travel_insurance",
        f"WORLDGUARD TRAVEL\nPolicy: WG-2026-9182\nTrip: Europe Jun 2026\n"
        f"Travelers: 3\nMedical limit: $100,000\nConfirmation: WG9K2L",
    )
    add(
        "27 Flood Insurance Quote",
        "flood_insurance",
        f"NFIP QUOTE\nProperty: {addr}\nAnnual premium estimate: $612\n"
        f"Coverage building: $250,000\nContents: $100,000",
    )
    add(
        "28 Medicare Card Priya",
        "medicare_card",
        f"MEDICARE\nName: {priya[0]}\nMedicare number: 1EG4-TE5-MK72\n"
        f"Part A: 09/01/2024\nPart B: 09/01/2024",
    )

    # --- Tax / employment (29-42) ---
    add(
        "29 Form 1040 Summary 2025",
        "tax_return",
        f"U.S. INDIVIDUAL INCOME TAX RETURN 2025\nFilers: {maya[0]} & {sam[0]}\n"
        f"AGI: $148,320\nTaxable income: $121,400\nRefund: $2,184\n"
        f"Wages (household): $151,870",
    )
    add(
        "30 W2 Sam 2025",
        "w2",
        f"Form W-2 Wage and Tax Statement 2025\nEmployee: {sam[0]}\n"
        f"Employer: Juniper Software LLC\nEIN: 74-3829106\n"
        f"Wages tips other compensation: $92,400\nFederal income tax withheld: $14,210",
    )
    add(
        "31 W2 Maya 2025",
        "w2",
        f"Form W-2 2025\nEmployee: {maya[0]}\nEmployer: Barton Design Studio\n"
        f"EIN: 74-9910283\nWages: $59,470",
    )
    add(
        "32 Form 1099 NEC Jordan",
        "1099",
        f"Form 1099-NEC 2025\nPayer: Harbor Fiber\nRecipient: {jordan[0]}\n"
        f"Nonemployee compensation: $18,400\nTIN: ***-**-8821",
    )
    add(
        "33 Property Tax Bill",
        "property_tax",
        f"TRAVIS COUNTY PROPERTY TAX\nOwner: {maya[0]} and {sam[0]}\n"
        f"Parcel: 448210-0917-0004\nAssessed value: $600,000\n"
        f"Amount due: $6,412.80\nDue: 2027-01-31\nAddress: {addr}",
    )
    add(
        "34 Pay Stub Sam Oct 2026",
        "pay_stub",
        f"JUNIPER SOFTWARE — PAY STATEMENT\nEmployee: {sam[0]}\n"
        f"Pay date: 30 Oct 2026\nGross pay: $3,553.85\nNet pay: $2,641.18\n"
        f"FICA: $271.87\nPeriod: 16 Oct 2026 – 31 Oct 2026",
    )
    add(
        "35 Offer Letter Leo",
        "offer_letter",
        f"OFFER OF EMPLOYMENT\nCandidate: {leo[0]}\nCompany: Northwind Analytics\n"
        f"Title: Software Engineer\nStart date: 03 Nov 2025\n"
        f"Base salary: $128,000\nSigning bonus: $10,000",
    )
    add(
        "36 Employment Verification Sam",
        "employment_verification",
        f"EMPLOYMENT VERIFICATION\nEmployee: {sam[0]}\nEmployer: Juniper Software LLC\n"
        f"Hired: 12 Mar 2019\nTitle: Staff Engineer\nStatus: Full-time",
    )
    add(
        "37 401k Statement Sam",
        "retirement_statement",
        f"JUNIPER 401(k)\nParticipant: {sam[0]}\nAccount: 401K-882194\n"
        f"Balance: $148,220.44\nAs of: 30 Sep 2026\nYTD contributions: $12,500",
    )
    add(
        "38 IRA Statement Maya",
        "retirement_statement",
        f"FIDELITY TRADITIONAL IRA\nOwner: {maya[0]}\nAccount: IRA-441902\n"
        f"Balance: $62,418.10\nAs of: 30 Sep 2026",
    )
    add(
        "39 Stock Option Grant Leo",
        "equity_grant",
        f"OPTION GRANT NOTICE\nRecipient: {leo[0]}\nShares: 4,000 ISO\n"
        f"Strike: $12.40\nGrant date: 03 Nov 2025\nVesting: 4 years, 1-year cliff",
    )
    add(
        "40 Expense Report Sam",
        "expense_report",
        f"EXPENSE REPORT\nEmployee: {sam[0]}\nPeriod: Oct 2026\n"
        f"Client dinner: $186.40\nAirfare Austin-Denver: $312.00\nTotal: $498.40\n"
        f"Report ID: EXP-2026-1018",
    )
    add(
        "41 Contractor Invoice Jordan",
        "invoice",
        f"INVOICE\nFrom: {jordan[0]}\nTo: Harbor Fiber\nInvoice: INV-9182\n"
        f"Consulting hours: 40 @ $125\nAmount due: $5,000.00\nDue: 15 Nov 2026",
    )
    add(
        "42 Unemployment Notice Priya",
        "benefits_notice",
        f"TEXAS WORKFORCE COMMISSION\nClaimant: {priya[0]}\n"
        f"Weekly benefit: $420\nClaim ID: TWC-882194\nEffective: 01 Oct 2026",
    )

    # --- Banking / housing (43-58) ---
    add(
        "43 Checking Statement Harbor",
        "bank_statement",
        f"HARBOR BANK CHECKING\nAccount holders: {maya[0]}, {sam[0]}\n"
        f"Account number: 4402188336\nStatement period: 01 Oct 2026 – 31 Oct 2026\n"
        f"Ending balance: $4,812.06",
    )
    add(
        "44 Savings Statement Harbor",
        "bank_statement",
        f"HARBOR BANK SAVINGS\nAccount: 4402189001\nOwner: {sam[0]}\n"
        f"Ending balance: $22,140.55\nInterest YTD: $186.20",
    )
    add(
        "45 Credit Card Statement",
        "credit_card_statement",
        f"HARBOR BANK VISA\nCard ending: 4419\nName: {maya[0]}\n"
        f"New balance: $1,246.40\nPayment due: 22 Nov 2026\n"
        f"Minimum payment: $45.00",
    )
    add(
        "46 Mortgage Statement",
        "mortgage_statement",
        f"PRAIRIE LENDING\nLoan: ML-884120\nBorrowers: {maya[0]}, {sam[0]}\n"
        f"Property: {addr}\nPrincipal balance: $401,220.18\n"
        f"Monthly payment: $2,286.15\nNext due: 01 Dec 2026",
    )
    add(
        "47 Auto Loan Statement",
        "auto_loan",
        f"HARBOR AUTO LOAN\nAccount: AL-229184\nBorrower: {sam[0]}\n"
        f"VIN: 7FARW2H91KE012345\nBalance: $18,420.00\nPayment: $412.33",
    )
    add(
        "48 Student Loan Leo",
        "student_loan",
        f"FEDLOAN SERVICING\nBorrower: {leo[0]}\nAccount: SL-9182044\n"
        f"Balance: $24,800.00\nMonthly payment: $268.00\nNext due: 15 Nov 2026",
    )
    add(
        "49 HELOC Statement",
        "heloc",
        f"HARBOR HELOC\nAccount: HL-44102\nCredit limit: $80,000\n"
        f"Drawn: $12,500.00\nRate: 7.25% variable\nProperty: {addr}",
    )
    add(
        "50 Juniper Deed",
        "deed",
        f"WARRANTY DEED\nBuyers: {maya[0]} and {sam[0]}\n"
        f"Property: {addr}\nSale price: $548,000\nDated: 15 August 2019\n"
        f"Recording number: 20190815004412",
    )
    add(
        "51 Salado Lease",
        "lease",
        f"RESIDENTIAL LEASE\nTenant: {leo[0]}\nLandlord: Elena Vasquez\n"
        f"Address: 512 Salado Street Apt 4B\nRent: $1,650\n"
        f"Term: 1 Aug 2025 through 31 July 2026\nDeposit: $1,650",
    )
    add(
        "52 HOA Statement",
        "hoa_statement",
        f"JUNIPER LANE HOA\nOwner: {sam[0]}\nAccount: HOA-418\n"
        f"Quarterly dues: $285.00\nDue: 01 Jan 2027\nBalance: $0.00",
    )
    add(
        "53 Wire Receipt House Closing",
        "wire_receipt",
        f"WIRE CONFIRMATION\nFrom: Harbor Bank\nTo: Travis Title Co\n"
        f"Amount: $109,600.00\nDate: 14 Aug 2019\nRef: WR-20190814-4418\n"
        f"Memo: Juniper Lane closing funds",
    )
    add(
        "54 Escrow Analysis",
        "escrow_analysis",
        f"PRAIRIE LENDING ESCROW ANALYSIS\nLoan: ML-884120\n"
        f"New monthly escrow: $612.40\nEffective: 01 Jan 2027\n"
        f"Projected tax: $6,412.80\nProjected insurance: $2,184.00",
    )
    add(
        "55 Certificate of Deposit",
        "cd_account",
        f"HARBOR BANK CD\nOwner: {maya[0]}\nAccount: CD-990182\n"
        f"Principal: $10,000\nAPY: 4.15%\nMatures: 15 May 2027",
    )
    add(
        "56 Brokerage Statement",
        "brokerage_statement",
        f"HARBOR INVEST\nAccount: BRK-441820\nOwner: {sam[0]}\n"
        f"Total value: $86,420.18\nAs of: 31 Oct 2026",
    )
    add(
        "57 Crypto Tax Lot Report",
        "crypto_report",
        f"COINBASE TAX CENTER\nUser: {jordan[0]}\nYear: 2025\n"
        f"Proceeds: $4,210.00\nCost basis: $3,180.00\nGain: $1,030.00",
    )
    add(
        "58 Zelle Receipt Rent",
        "payment_receipt",
        f"ZELLE PAYMENT\nFrom: {leo[0]}\nTo: Elena Vasquez\n"
        f"Amount: $1,650.00\nDate: 01 Nov 2026\nMemo: November rent Salado",
    )

    # --- Utilities / household bills (59-72) ---
    add(
        "59 Electric Bill Lakeview",
        "utility_bill",
        f"LAKEVIEW ELECTRIC\nAccount: FVT-ELEC-118\nService: {addr}\n"
        f"Amount due: $155.44\nDue: 2026-08-08\nUsage: 812 kWh",
    )
    add(
        "60 Water Bill Lakeview",
        "utility_bill",
        f"LAKEVIEW WATER\nAccount: FVT-WATER-118\nAmount due: $68.70\n"
        f"Due: 2026-08-15\nService: {addr}",
    )
    add(
        "61 Gas Bill",
        "utility_bill",
        f"LONE STAR GAS\nAccount: GS-4402918\nCustomer: {sam[0]} and {maya[0]}\n"
        f"Amount due: $60.99\nDue: 2026-11-06\nService: {addr}",
    )
    add(
        "62 Internet Bill Harbor Fiber",
        "utility_bill",
        f"HARBOR FIBER\nAccount: HF-7782104\nPlan: 1 Gig\n"
        f"Amount due: $94.99\nDue: 2026-11-12\nService: {addr}",
    )
    add(
        "63 Mobile Phone Bill",
        "utility_bill",
        f"RIVER MOBILE\nAccount: RM-441902\nLines: 3\n"
        f"Amount due: $148.20\nDue: 2026-11-18\nPrimary: {maya[0]}",
    )
    add(
        "64 Trash Bill",
        "utility_bill",
        f"AUSTIN RESOURCE RECOVERY\nAccount: ARR-9182\n"
        f"Amount due: $42.50\nDue: 2026-11-30\nService: {addr}",
    )
    add(
        "65 Home Security Bill",
        "utility_bill",
        f"SAFEHOME SECURITY\nAccount: SH-22918\n"
        f"Monthly: $39.99\nDue: 2026-11-05\nMonitoring: 24/7",
    )
    add(
        "66 Streaming Bundle Receipt",
        "subscription",
        f"STREAM+ FAMILY\nSubscriber: {sam[0]}\nPlan: Family\n"
        f"Amount: $22.99\nBilled: 01 Nov 2026\nNext bill: 01 Dec 2026",
    )
    add(
        "67 Gym Membership",
        "membership",
        f"BARTON CREEK FITNESS\nMember: {maya[0]}\nMember ID: BCF-4418\n"
        f"Monthly dues: $68.00\nStatus: Active\nSince: 01 Feb 2024",
    )
    add(
        "68 Library Card",
        "membership",
        f"AUSTIN PUBLIC LIBRARY\nCardholder: {ava[0]}\nCard: APL-9182044\n"
        f"Expires: 22 Apr 2029\nBranch: Barton Creek",
    )
    add(
        "69 Warehouse Club Membership",
        "membership",
        f"COSTWELL MEMBERSHIP\nName: {sam[0]}\nMember #: 111 334 552 918\n"
        f"Type: Gold Star\nRenews: 15 Mar 2027",
    )
    add(
        "70 Parking Permit",
        "permit",
        f"CITY OF AUSTIN PARKING PERMIT\nZone: R-12\nVehicle: RVR 4418\n"
        f"Permit: PK-2026-9182\nExpires: 31 Dec 2026\nHolder: {sam[0]}",
    )
    add(
        "71 Toll Tag Statement",
        "toll_statement",
        f"TXTAG STATEMENT\nTag: 1844299182\nAccount holder: {maya[0]}\n"
        f"Period charges: $28.40\nBalance: $41.60",
    )
    add(
        "72 Solar Lease Statement",
        "solar_lease",
        f"SUNPATH SOLAR\nCustomer: {sam[0]}\nSystem: 6.2 kW\n"
        f"Monthly lease: $98.40\nProduction Oct 2026: 742 kWh\nAddress: {addr}",
    )

    # --- Medical / school / kids (73-88) ---
    add(
        "73 Clinic Bill Ava",
        "medical_bill",
        f"RIVERSIDE PEDIATRICS\nPatient: {ava[0]}\nAccount: CL-552910\n"
        f"Visit: 12 Oct 2026 well-child\nPatient responsibility: $160.00\n"
        f"Due: 12 Nov 2026\nProvider: Dr. Okafor",
    )
    add(
        "74 Vaccination Record Ava",
        "vaccination_record",
        f"IMMUNIZATION RECORD\nPatient: {ava[0]}\nDOB: {ava[3]}\n"
        f"MMR dose 2: 05/10/2023\nDTaP: 04/22/2022\nClinic: Riverside Pediatrics",
    )
    add(
        "75 Lab Results Maya",
        "lab_results",
        f"QUEST LAB REPORT\nPatient: {maya[0]}\nCollected: 03 Oct 2026\n"
        f"HbA1c: 5.2%\nLDL: 98 mg/dL\nOrdering physician: Dr. Priya Patel",
    )
    add(
        "76 Pharmacy Receipt",
        "pharmacy_receipt",
        f"BARTON PHARMACY\nPatient: {sam[0]}\nRx: 4482191\n"
        f"Amoxicillin 500mg\nAmount paid: $12.40\nDate: 18 Oct 2026",
    )
    add(
        "77 Dental Claim",
        "dental_claim",
        f"DENTAL CLAIM SUMMARY\nPatient: {ava[0]}\nSubscriber: {sam[0]}\n"
        f"Procedure: D1120 prophylaxis\nPlan paid: $72.00\nPatient: $0.00",
    )
    add(
        "78 Glasses Prescription Maya",
        "vision_prescription",
        f"EYEGLASS PRESCRIPTION\nPatient: {maya[0]}\nOD: -1.25\nOS: -1.50\n"
        f"PD: 62\nDate: 09 Sep 2026\nOptometrist: Dr. Helen Cho",
    )
    add(
        "79 Mental Health Receipt",
        "medical_receipt",
        f"AUSTIN COUNSELING\nClient: {jordan[0]}\nSession: 22 Oct 2026\n"
        f"Amount paid: $140.00\nCPT: 90837\nReceipt: AC-22918",
    )
    add(
        "80 Hospital ER Summary Leo",
        "medical_summary",
        f"SETON ER DISCHARGE\nPatient: {leo[0]}\nDate: 04 Jul 2026\n"
        f"Diagnosis: sprain, left ankle\nFollow up: ortho in 7 days\n"
        f"Account: ER-918204",
    )
    add(
        "81 Report Card Ava",
        "school_report",
        f"BARTON CREEK ELEMENTARY\nStudent: {ava[0]}\nGrade: 2nd grade\n"
        f"Teacher: Ms. Helen Cho\nTerm: Fall 2026\nReading: Exceeds\nMath: Meets",
    )
    add(
        "82 School Enrollment Ava",
        "school_enrollment",
        f"ENROLLMENT CONFIRMATION\nStudent: {ava[0]}\nSchool: Barton Creek Elementary\n"
        f"School year: 2026-2027\nStudent ID: BCE-441902\nBus: Route 12",
    )
    add(
        "83 Tuition Invoice Preschool",
        "tuition_invoice",
        f"LITTLE OAK PRESCHOOL\nStudent: {ava[0]}\nInvoice: LO-2026-10\n"
        f"Tuition Oct 2026: $1,150.00\nDue: 01 Oct 2026\nStatus: Paid",
    )
    add(
        "84 IEP Meeting Notes Ava",
        "iep_notes",
        f"IEP TEAM NOTES\nStudent: {ava[0]}\nDate: 14 Sep 2026\n"
        f"Goals: reading fluency\nNext review: 14 Sep 2027\n"
        f"Case manager: Ms. Helen Cho",
    )
    add(
        "85 Camp Registration Ava",
        "camp_registration",
        f"SUMMER CAMP REGISTRATION\nCamper: {ava[0]}\nCamp: Barton Nature Camp\n"
        f"Dates: 06 Jul 2026 – 17 Jul 2026\nFee: $480\nConfirmation: CAMP-9182",
    )
    add(
        "86 Pediatrician Referral",
        "referral",
        f"REFERRAL\nPatient: {ava[0]}\nFrom: Dr. Okafor\nTo: Dell Children's ENT\n"
        f"Reason: recurrent otitis\nDate: 12 Oct 2026\nAuth: REF-552910",
    )
    add(
        "87 Blood Type Card Family",
        "medical_card",
        f"FAMILY BLOOD TYPES (saved for travel)\n{maya[0]}: O positive\n"
        f"{sam[0]}: A negative\n{ava[0]}: O positive\n{leo[0]}: B positive",
    )
    add(
        "88 Advance Directive Maya",
        "advance_directive",
        f"ADVANCE DIRECTIVE\nPrincipal: {maya[0]}\nAgent: {sam[0]}\n"
        f"Signed: 02 May 2024\nWitnesses: 2\nOn file with Dr. Priya Patel",
    )

    # --- Vehicles / misc / warranties (89-100) ---
    add(
        "89 Vehicle Registration",
        "vehicle_registration",
        f"TEXAS VEHICLE REGISTRATION\nOwner: {sam[0]}\nPlate: RVR 4418\n"
        f"VIN: 7FARW2H91KE012345\nExpiration date: 04/30/2027\n"
        f"Make/Model: 2019 Honda CR-V",
    )
    add(
        "90 Vehicle Title",
        "vehicle_title",
        f"CERTIFICATE OF TITLE\nOwner: {sam[0]}\nVIN: 7FARW2H91KE012345\n"
        f"Title number: 123456789012\nLienholder: Harbor Auto Loan",
    )
    add(
        "91 Car Inspection Report",
        "inspection",
        f"TEXAS SAFETY INSPECTION\nVIN: 7FARW2H91KE012345\n"
        f"Passed: 18 Apr 2026\nStation: Juniper Auto Care\nSticker: 2027",
    )
    add(
        "92 Hardware Store Receipt",
        "retail_receipt",
        f"HILL COUNTRY HARDWARE\nDate: 22 Oct 2026\n"
        f"Paint 2gal: $64.00\nBrush set: $15.99\nTax: $6.48\nTotal: $86.47\n"
        f"Card ending 4419",
    )
    add(
        "93 Appliance Warranty Fridge",
        "warranty",
        f"WARRANTY CERTIFICATE\nProduct: Northwind Fridge NX-440\n"
        f"Serial: NWFRIDGE4418\nPurchase: 15 Aug 2019\nCoverage ends: 15 Aug 2027\n"
        f"Owner: {maya[0]}",
    )
    add(
        "94 Laptop Warranty Sam",
        "warranty",
        f"APPLECARE+\nDevice: MacBook Pro\nSerial: C02MOCK4418\n"
        f"Owner: {sam[0]}\nCoverage ends: 12 Mar 2027\nAgreement: AC-9182044",
    )
    add(
        "95 Home Warranty Contract",
        "home_warranty",
        f"SHIELD HOME WARRANTY\nProperty: {addr}\nPlan: Plus\n"
        f"Contract: SHW-441902\nRenews: 01 Aug 2027\nAnnual: $612",
    )
    add(
        "96 Pet Rabies Certificate",
        "pet_record",
        f"RABIES VACCINATION CERTIFICATE\nAnimal: Mango\nSpecies: Canine\n"
        f"Owner: {sam[0]}\nVaccine date: 03 Mar 2026\nExpires: 03 Mar 2027\n"
        f"Tag: TX-918204",
    )
    add(
        "97 Will Summary Couple",
        "estate_document",
        f"LAST WILL SUMMARY\nTestators: {maya[0]}, {sam[0]}\n"
        f"Executor: {priya[0]}\nGuardian for minor: {leo[0]}\n"
        f"Signed: 14 June 2020\nAttorney: Helen Cho LLP",
    )
    add(
        "98 Power of Attorney Sam",
        "power_of_attorney",
        f"DURABLE POWER OF ATTORNEY\nPrincipal: {sam[0]}\nAgent: {maya[0]}\n"
        f"Signed: 14 June 2020\nEffective: immediately",
    )
    add(
        "99 Wifi Password Card",
        "network_info",
        f"HOME NETWORK\nSSID: JuniperLane-5G\nPassword location: on the back of the router\n"
        f"Guest SSID: JuniperGuest\nOwner: {sam[0]} household",
    )
    add(
        "100 Family Doctor Card",
        "provider_card",
        f"FAMILY CARE\nFamily doctor: Dr. Priya Patel\nClinic: Barton Family Medicine\n"
        f"Phone: (512) 555-0144\nPatients: {maya[1]}, {sam[1]}, {ava[1]}\n"
        f"Pediatrician for Ava: Dr. Okafor",
    )

    # --- Batch 2: more people, prescriptions, banks, travel, expiries (101-180) ---
    add(
        "101 Passport Nathan",
        "passport",
        f"PASSPORT DETAILS\nFull name: {nathan[0].upper()}\nSurname: {nathan[2].upper()}\n"
        f"Given names: {nathan[1].upper()}\nPassport number: E55190283\nNationality: USA\n"
        f"Sex: M\nDate of birth: {nathan[3]}\nDate of expiry: 2028-03-08\n"
        f"Date of issue: 2018-03-09",
    )
    add(
        "102 Passport Natalie",
        "passport",
        f"PASSPORT DETAILS\nFull name: {natalie[0].upper()}\nSurname: {natalie[2].upper()}\n"
        f"Given names: {natalie[1].upper()}\nPassport number: F77201844\nNationality: USA\n"
        f"Sex: F\nDate of birth: {natalie[3]}\nDate of expiry: 2029-12-01\n"
        f"Place of birth: Dallas, TX",
    )
    add(
        "103 Passport Priya",
        "passport",
        f"PASSPORT DETAILS\nFull name: {priya[0].upper()}\nSurname: NAIR\n"
        f"Given names: PRIYA\nPassport number: Z88102945\nNationality: IND\n"
        f"Date of birth: {priya[3]}\nDate of expiry: 2027-09-11",
    )
    add(
        "104 Drivers Licence Sam",
        "drivers_licence",
        f"TEXAS DRIVER LICENSE\nName: {sam[0]}\nLicence number: 66102847\n"
        f"Date of birth: 19 NOV 1986\nExpires: 19 NOV 2027\nClass: C\nAddress: {addr}",
    )
    add(
        "105 Drivers Licence Nathan",
        "drivers_licence",
        f"TEXAS DRIVER LICENSE\nName: {nathan[0]}\nLicence number: 33918026\n"
        f"Date of birth: 08 MAR 1995\nExpires: 08 MAR 2028\nClass: C",
    )
    add(
        "106 Drivers Licence Natalie",
        "drivers_licence",
        f"TEXAS DRIVER LICENSE\nName: {natalie[0]}\nLicence number: 22918440\n"
        f"Date of birth: 01 DEC 1990\nExpires: 01 DEC 2026\nClass: C",
    )
    add(
        "107 Social Security Card Sam",
        "ssn_card",
        f"SOCIAL SECURITY\nName: {sam[0]}\nNumber: ***-**-2291\n"
        f"(Mock card; full SSN intentionally masked.)",
    )
    add(
        "108 Social Security Card Ava",
        "ssn_card",
        f"SOCIAL SECURITY\nName: {ava[0]}\nNumber: ***-**-9182\n"
        f"(Mock card; full SSN intentionally masked.)",
    )
    add(
        "109 State ID Natalie",
        "state_id",
        f"TEXAS IDENTIFICATION CARD\nName: {natalie[0]}\nID number: 88029173\n"
        f"Date of birth: {natalie[3]}\nExpires: 01 DEC 2028",
    )
    add(
        "110 H4 Visa Natalie",
        "visa",
        f"H-4 VISA\nFull name: {natalie[0]}\nControl number: 20259881234001\n"
        f"Receipt number: LIN2599881234\nBirth Date: 01DEC1990\n"
        f"Valid from: 15 JAN 2026\nValid until: 14 JAN 2029",
    )
    add(
        "111 I94 Travel History Sam",
        "travel_history",
        f"I-94 TRAVEL HISTORY\nTraveler: {sam[0]}\n"
        f"Arrival 12 MAR 2024 JFK from LHR\nDeparture 28 MAR 2024 JFK to LHR\n"
        f"Arrival 03 NOV 2025 AUS from MEX\nDeparture 08 NOV 2025 AUS to MEX",
    )
    add(
        "112 I94 Travel History Maya",
        "travel_history",
        f"I-94 TRAVEL HISTORY\nTraveler: {maya[0]}\n"
        f"Arrival 12 MAR 2024 JFK from LHR\nDeparture 28 MAR 2024 JFK to LHR\n"
        f"Arrival 12 JUN 2025 AUS from CUN\nDeparture 19 JUN 2025 AUS to CUN",
    )
    add(
        "113 Glasses Prescription Sam",
        "vision_prescription",
        f"EYEGLASS PRESCRIPTION\nPatient: {sam[0]}\nOD: -0.75\nOS: -1.00\n"
        f"PD: 64\nDate: 14 Jan 2026\nOptometrist: Dr. Helen Cho",
    )
    add(
        "114 Glasses Prescription Leo",
        "vision_prescription",
        f"EYEGLASS PRESCRIPTION\nPatient: {leo[0]}\nOD: -2.00\nOS: -2.25\n"
        f"PD: 63\nDate: 02 Mar 2026\nOptometrist: Dr. Helen Cho",
    )
    add(
        "115 Glasses Prescription Ava",
        "vision_prescription",
        f"EYEGLASS PRESCRIPTION\nPatient: {ava[0]}\nOD: +0.50\nOS: +0.50\n"
        f"PD: 54\nDate: 20 Aug 2026\nOptometrist: Dr. Helen Cho\n"
        f"Note: pediatric exam",
    )
    add(
        "116 Contact Lens Prescription Maya",
        "contact_lens_prescription",
        f"CONTACT LENS PRESCRIPTION\nPatient: {maya[0]}\n"
        f"OD: -1.25 8.6/14.2 Biotrue\nOS: -1.50 8.6/14.2 Biotrue\n"
        f"Expires: 09 Sep 2027\nOptometrist: Dr. Helen Cho",
    )
    add(
        "117 Glasses Prescription Nathan",
        "vision_prescription",
        f"EYEGLASS PRESCRIPTION\nPatient: {nathan[0]}\nOD: -3.25\nOS: -3.00\n"
        f"PD: 66\nDate: 11 Feb 2026\nOptometrist: Clearview Optical",
    )
    add(
        "118 Glasses Prescription Natalie",
        "vision_prescription",
        f"EYEGLASS PRESCRIPTION\nPatient: {natalie[0]}\nOD: -0.50\nOS: -0.75\n"
        f"PD: 61\nDate: 30 Jun 2026\nOptometrist: Clearview Optical",
    )
    add(
        "119 Lab Results Sam",
        "lab_results",
        f"QUEST LAB REPORT\nPatient: {sam[0]}\nCollected: 11 Sep 2026\n"
        f"Cholesterol total: 188 mg/dL\nHDL: 52\nLDL: 110\n"
        f"Ordering physician: Dr. Priya Patel",
    )
    add(
        "120 Lab Results Leo",
        "lab_results",
        f"LABCORP REPORT\nPatient: {leo[0]}\nCollected: 22 Jul 2026\n"
        f"CBC: within normal limits\nVitamin D: 28 ng/mL\n"
        f"Ordering physician: Dr. Helen Cho",
    )
    add(
        "121 Vaccination Record Maya",
        "vaccination_record",
        f"IMMUNIZATION RECORD\nPatient: {maya[0]}\nDOB: {maya[3]}\n"
        f"COVID booster: 15 Oct 2025\nTdap: 02 May 2021\nFlu: 08 Oct 2026\n"
        f"Clinic: Barton Family Medicine",
    )
    add(
        "122 Vaccination Record Sam",
        "vaccination_record",
        f"IMMUNIZATION RECORD\nPatient: {sam[0]}\nDOB: {sam[3]}\n"
        f"COVID booster: 15 Oct 2025\nTdap: 19 Nov 2020\nFlu: 08 Oct 2026",
    )
    add(
        "123 Pharmacy Receipt Maya",
        "pharmacy_receipt",
        f"BARTON PHARMACY\nPatient: {maya[0]}\nRx: 5529180\n"
        f"Lisinopril 10mg\nAmount paid: $8.20\nDate: 02 Nov 2026",
    )
    add(
        "124 Dental Claim Maya",
        "dental_claim",
        f"DENTAL CLAIM SUMMARY\nPatient: {maya[0]}\nSubscriber: {sam[0]}\n"
        f"Procedure: D2740 crown\nPlan paid: $620.00\nPatient: $180.00\n"
        f"Claim: DC-2026-4418",
    )
    add(
        "125 Clinic Bill Sam",
        "medical_bill",
        f"BARTON FAMILY MEDICINE\nPatient: {sam[0]}\nAccount: CL-229184\n"
        f"Visit: 11 Sep 2026 annual physical\nPatient responsibility: $40.00\n"
        f"Due: 11 Oct 2026\nProvider: Dr. Priya Patel",
    )
    add(
        "126 Checking Statement Pioneer",
        "bank_statement",
        f"PIONEER CREDIT UNION\nAccount holder: {maya[0]}\n"
        f"Checking account number: 8821044591\nRouting: 311981234\n"
        f"Ending balance: $4,218.60\nPeriod ending: 31 Oct 2026",
    )
    add(
        "127 Savings Statement Harbor",
        "bank_statement",
        f"HARBOR BANK SAVINGS\nAccount holder: {sam[0]}\n"
        f"Savings account number: 5501829934\nRouting: 111000025\n"
        f"Balance: $22,410.18\nAPY: 4.15%",
    )
    add(
        "128 Joint Checking Frost",
        "bank_statement",
        f"FROST BANK\nJoint checking\nAccount holders: {maya[0]}, {sam[0]}\n"
        f"Account number: 1002948576\nRouting: 114000093\n"
        f"Ending balance: $8,902.44",
    )
    add(
        "129 Business Checking Leo",
        "bank_statement",
        f"HARBOR BANK BUSINESS\nAccount holder: {leo[0]}\n"
        f"DBA: Rivera Consulting\nAccount number: 4409182736\n"
        f"Balance: $6,140.00",
    )
    add(
        "130 Credit Card Amex Maya",
        "credit_card_statement",
        f"AMERICAN EXPRESS\nCardmember: {maya[0]}\nCard ending: 1004\n"
        f"New balance: $842.10\nPayment due: 18 Nov 2026\nMinimum: $35.00",
    )
    add(
        "131 Credit Card Chase Sam",
        "credit_card_statement",
        f"CHASE FREEDOM\nCardmember: {sam[0]}\nCard ending: 2281\n"
        f"New balance: $1,902.55\nPayment due: 25 Nov 2026\nMinimum: $48.00",
    )
    add(
        "132 Mortgage Statement",
        "mortgage_statement",
        f"HARBOR MORTGAGE\nBorrowers: {maya[0]} and {sam[0]}\n"
        f"Loan number: 4418-9021\nProperty: {addr}\n"
        f"Principal balance: $318,420.00\nMonthly payment: $2,184.60\n"
        f"Next due: 01 Dec 2026",
    )
    add(
        "133 HOA Statement",
        "hoa_statement",
        f"JUNIPER LANE HOA\nOwner: {sam[0]}\nAccount: HOA-418\n"
        f"Quarterly dues: $240.00\nDue: 01 Jan 2027\nAddress: {addr}",
    )
    add(
        "134 Lease Agreement Leo",
        "lease",
        f"RESIDENTIAL LEASE\nTenant: {leo[0]}\nLandlord: Salado Properties LLC\n"
        f"Address: {leo_addr}\nRent: $1,650 / month\n"
        f"Lease start: 01 Aug 2025\nLease end: 31 Jul 2027\nDeposit: $1,650",
    )
    add(
        "135 Rental Application Natalie",
        "rental_application",
        f"RENTAL APPLICATION\nApplicant: {natalie[0]}\nDesired move-in: 01 Feb 2027\n"
        f"Employer: Dell Children's\nMonthly income: $6,800\n"
        f"Reference: {priya[0]}",
    )
    add(
        "136 Life Insurance Sam",
        "life_insurance",
        f"RIVER BEND LIFE\nInsured: {sam[0]}\nPolicy: LB-220919\n"
        f"Face amount: $500,000\nBeneficiary: {maya[0]}\nPremium: $38.00 monthly",
    )
    add(
        "137 Health Insurance Card Leo",
        "health_insurance",
        f"NORTHWIND HEALTH\nMember: {leo[0]}\nMember ID: NWH228104\n"
        f"Group number: 44190\nPlan: EPO Individual\nEffective: 01 Nov 2025",
    )
    add(
        "138 Dental Insurance Card Maya",
        "dental_insurance",
        f"BRIGHTSMILE DENTAL\nSubscriber: {maya[0]}\nMember ID: DS-441902\n"
        f"Group: 44021\nPlan: Family Dental Plus\nDependent: {ava[1]}",
    )
    add(
        "139 Car Insurance Card Maya",
        "auto_insurance",
        f"HARBOR AUTO\nPolicy: HA-5521-0098\nAdditional driver: {maya[0]}\n"
        f"VIN: 7FARW2H91KE012345\nPeriod: 01 Aug 2026 to 01 Feb 2027",
    )
    add(
        "140 W2 Leo 2025",
        "w2",
        f"Form W-2 2025\nEmployee: {leo[0]}\nEmployer: Northwind Analytics\n"
        f"EIN: 74-2209183\nWages: $118,200\nFederal income tax withheld: $22,410",
    )
    add(
        "141 W2 Nathan 2025",
        "w2",
        f"Form W-2 2025\nEmployee: {nathan[0]}\nEmployer: Clearview Optical\n"
        f"EIN: 74-8810294\nWages: $54,800",
    )
    add(
        "142 Pay Stub Maya Oct 2026",
        "pay_stub",
        f"BARTON DESIGN — PAY STATEMENT\nEmployee: {maya[0]}\n"
        f"Pay date: 31 Oct 2026\nGross pay: $2,287.00\nNet pay: $1,742.18\n"
        f"Period: 16 Oct 2026 – 31 Oct 2026",
    )
    add(
        "143 Offer Letter Natalie",
        "offer_letter",
        f"OFFER OF EMPLOYMENT\nCandidate: {natalie[0]}\nCompany: Dell Children's\n"
        f"Title: Pediatric Nurse\nStart date: 15 Jan 2026\n"
        f"Base salary: $82,000\nShift: nights",
    )
    add(
        "144 401k Statement Maya",
        "retirement_statement",
        f"BARTON 401(k)\nParticipant: {maya[0]}\nAccount: 401K-441902\n"
        f"Balance: $71,220.10\nAs of: 30 Sep 2026\nYTD contributions: $8,400",
    )
    add(
        "145 Brokerage Statement Sam",
        "brokerage_statement",
        f"VANGUARD BROKERAGE\nAccount holder: {sam[0]}\nAccount: VG-9182044\n"
        f"Total value: $96,418.22\nAs of: 31 Oct 2026\n"
        f"Holdings: VTSAX $62,100 · VXUS $34,318.22",
    )
    add(
        "146 College 529 Ava",
        "529_statement",
        f"TEXAS 529 PLAN\nBeneficiary: {ava[0]}\nOwner: {maya[0]}\n"
        f"Account: 529-4418\nBalance: $28,410.55\nAs of: 30 Sep 2026",
    )
    add(
        "147 Electric Bill Nov 2026",
        "utility_bill",
        f"AUSTIN ENERGY\nService address: {addr}\nAccount: AE-918204\n"
        f"Amount due: $142.80\nDue date: 22 Nov 2026\n"
        f"Usage: 820 kWh\nCustomer: {sam[0]}",
    )
    add(
        "148 Gas Bill Nov 2026",
        "utility_bill",
        f"TEXAS GAS SERVICE\nService address: {addr}\nAccount: TG-441902\n"
        f"Amount due: $38.40\nDue date: 28 Nov 2026\nCustomer: {maya[0]}",
    )
    add(
        "149 Water Bill Oct 2026",
        "utility_bill",
        f"AUSTIN WATER\nService address: {addr}\nAccount: AW-229184\n"
        f"Amount due: $64.20\nDue date: 15 Nov 2026\nCustomer: {sam[0]}",
    )
    add(
        "150 Internet Bill Spectrum",
        "utility_bill",
        f"SPECTRUM\nAccount holder: {sam[0]}\nAccount: SP-9182044\n"
        f"Plan: Gigabit\nAmount due: $89.99\nDue: 05 Dec 2026\nAddress: {addr}",
    )
    add(
        "151 Mobile Bill Family",
        "utility_bill",
        f"VERIZON WIRELESS\nAccount: VZ-4418902\nLines: {maya[1]}, {sam[1]}, {leo[1]}\n"
        f"Amount due: $168.40\nDue: 12 Dec 2026\nAutopay: Harbor ****4419",
    )
    add(
        "152 Streaming Netflix Receipt",
        "subscription_receipt",
        f"NETFLIX\nPlan: Premium\nAccount email on file with {maya[0]}\n"
        f"Charged: $22.99 on 01 Nov 2026\nCard ending 4419",
    )
    add(
        "153 Gym Membership Sam",
        "membership",
        f"BARTON GYM\nMember: {sam[0]}\nMember ID: BG-22918\n"
        f"Plan: Family\nRenews: 01 Mar 2027\nMonthly: $68.00",
    )
    add(
        "154 Library Card Ava",
        "membership",
        f"AUSTIN PUBLIC LIBRARY\nCardholder: {ava[0]}\nCard number: 2004418902184\n"
        f"Guardian: {maya[0]}\nExpires: 22 Apr 2029",
    )
    add(
        "155 Library Card Maya",
        "membership",
        f"AUSTIN PUBLIC LIBRARY\nCardholder: {maya[0]}\nCard number: 2004418902100\n"
        f"Expires: 02 May 2028",
    )
    add(
        "156 TSA Precheck Sam",
        "trusted_traveler",
        f"TSA PRECHECK\nName: {sam[0]}\nKnown Traveler Number: 9812044182\n"
        f"Expires: 19 Nov 2029",
    )
    add(
        "157 Global Entry Maya",
        "trusted_traveler",
        f"GLOBAL ENTRY\nName: {maya[0]}\nPASSID: 9812044190\n"
        f"Expires: 02 May 2030\nMembership number: GE-441902",
    )
    add(
        "158 Jury Summons Sam",
        "jury_summons",
        f"TRAVIS COUNTY JURY SUMMONS\nJuror: {sam[0]}\n"
        f"Report date: 12 Jan 2027\nBadge: J-918204\n"
        f"Courthouse: 1000 Guadalupe St, Austin, TX",
    )
    add(
        "159 Voter Registration Maya",
        "voter_registration",
        f"TEXAS VOTER REGISTRATION\nName: {maya[0]}\nVUID: 1182044182\n"
        f"Precinct: 314\nAddress: {addr}\nStatus: Active",
    )
    add(
        "160 Vehicle Registration Leo",
        "vehicle_registration",
        f"TEXAS VEHICLE REGISTRATION\nOwner: {leo[0]}\nPlate: LEO 2291\n"
        f"VIN: 5YJSA1E26FF012345\nExpiration date: 07/15/2027\n"
        f"Make/Model: 2018 Toyota Corolla",
    )
    add(
        "161 Parking Ticket Sam",
        "citation",
        f"CITY OF AUSTIN PARKING CITATION\nPlate: RVR 4418\n"
        f"Citation: PK-2026-44182\nAmount: $45.00\n"
        f"Issued: 18 Oct 2026\nDue: 18 Nov 2026\nLocation: S Congress Ave",
    )
    add(
        "162 Home Appraisal 2026",
        "appraisal",
        f"RESIDENTIAL APPRAISAL\nProperty: {addr}\nOwner: {maya[0]} / {sam[0]}\n"
        f"Appraised value: $615,000\nEffective date: 15 Jun 2026\n"
        f"Appraiser: Helen Cho Appraisals",
    )
    add(
        "163 Flood Zone Letter",
        "property_letter",
        f"FLOOD ZONE DETERMINATION\nProperty: {addr}\nZone: X (minimal risk)\n"
        f"Community: City of Austin\nDate: 02 Feb 2026\nOwner: {sam[0]}",
    )
    add(
        "164 Pest Control Contract",
        "service_contract",
        f"JUNIPER PEST CONTROL\nCustomer: {maya[0]}\nProperty: {addr}\n"
        f"Plan: Quarterly\nNext service: 10 Dec 2026\nAnnual: $360",
    )
    add(
        "165 Lawn Service Invoice",
        "invoice",
        f"GREENLANE LAWNS\nCustomer: {sam[0]}\nInvoice: GL-2026-10\n"
        f"October service: $95.00\nPaid: 05 Nov 2026\nAddress: {addr}",
    )
    add(
        "166 School Emergency Card Ava",
        "school_form",
        f"EMERGENCY CONTACT CARD\nStudent: {ava[0]}\nSchool: Barton Creek Elementary\n"
        f"Parent 1: {maya[0]} (512) 555-0102\nParent 2: {sam[0]} (512) 555-0103\n"
        f"Doctor: Dr. Okafor\nAllergies: none listed",
    )
    add(
        "167 After School Care Ava",
        "school_enrollment",
        f"AFTER-SCHOOL CARE\nStudent: {ava[0]}\nProgram: Barton Aftercare\n"
        f"Days: Mon–Fri\nFee: $280 / month\nPickup PIN: 4418\n"
        f"Authorized pickup: {maya[0]}, {sam[0]}, {leo[0]}",
    )
    add(
        "168 Swim Lesson Receipt Ava",
        "activity_receipt",
        f"AUSTIN AQUATICS\nStudent: {ava[0]}\nSession: Fall 2026 Level 3\n"
        f"Amount paid: $160.00\nDates: Sep–Nov 2026\nReceipt: AA-9182",
    )
    add(
        "169 Piano Lesson Invoice Ava",
        "activity_receipt",
        f"BARTON MUSIC STUDIO\nStudent: {ava[0]}\nTeacher: Ms. Ortega\n"
        f"October lessons: $140.00\nInvoice: BM-2026-10\nGuardian: {maya[0]}",
    )
    add(
        "170 Pet Microchip Mango",
        "pet_record",
        f"MICROCHIP REGISTRATION\nAnimal: Mango\nChip: 981000441890218\n"
        f"Owner: {sam[0]}\nSecondary: {maya[0]}\nClinic: South Austin Vet\n"
        f"Registered: 03 Mar 2022",
    )
    add(
        "171 Pet Boarding Receipt",
        "pet_record",
        f"HAPPY TAILS BOARDING\nPet: Mango\nOwner: {maya[0]}\n"
        f"Stay: 12 Jun 2026 – 28 Jun 2026\nTotal: $720.00\nReceipt: HT-918204",
    )
    add(
        "172 Warranty Dishwasher",
        "warranty",
        f"WARRANTY CERTIFICATE\nProduct: Northwind Dishwasher DW-220\n"
        f"Serial: NWDW4418\nPurchase: 20 Jan 2024\nCoverage ends: 20 Jan 2027\n"
        f"Owner: {sam[0]}",
    )
    add(
        "173 Phone Warranty Maya",
        "warranty",
        f"APPLECARE+\nDevice: iPhone\nSerial: DNQMOCK4418\n"
        f"Owner: {maya[0]}\nCoverage ends: 14 Jun 2027\nAgreement: AC-4419021",
    )
    add(
        "174 Travel Itinerary Mexico 2025",
        "travel_itinerary",
        f"TRIP ITINERARY\nTravelers: {maya[1]}, {sam[1]}\n"
        f"Outbound: 12 Jun 2025 AUS → CUN AA 574\nReturn: 19 Jun 2025 CUN → AUS AA 575\n"
        f"Hotel: Hyatt Ziva Cancun\nConfirmation: MX5KPL",
    )
    add(
        "175 Hotel Folio Cancun",
        "hotel_folio",
        f"HOTEL FOLIO\nGuest: {sam[0]}\nProperty: Hyatt Ziva Cancun\n"
        f"Stay: 12–19 Jun 2025\nRoom: 1842\nTotal charged: $2,184.00\n"
        f"Confirmation: MX5KPL",
    )
    add(
        "176 Flight Receipt Europe 2026",
        "travel_receipt",
        f"AMERICAN AIRLINES RECEIPT\nPassengers: {maya[0]}, {sam[0]}, {ava[0]}\n"
        f"AUS-CDG 12 Jun 2026 / CDG-AUS 28 Jun 2026\n"
        f"Total: $2,640.00\nConfirmation: KX9MPL\nTicket: 0012184491822",
    )
    add(
        "177 COVID Test Result Ava",
        "lab_results",
        f"COVID-19 PCR RESULT\nPatient: {ava[0]}\nCollected: 10 Jun 2025\n"
        f"Result: Not Detected\nLab: Quest\nOrdering: travel clearance",
    )
    add(
        "178 Blood Type Card Nathan",
        "medical_card",
        f"BLOOD TYPE CARD\nName: {nathan[0]}\nBlood type: AB positive\n"
        f"Emergency contact: {maya[0]}\nIssued: Barton Family Medicine",
    )
    add(
        "179 Advance Directive Sam",
        "advance_directive",
        f"ADVANCE DIRECTIVE\nPrincipal: {sam[0]}\nAgent: {maya[0]}\n"
        f"Alternate: {priya[0]}\nSigned: 14 June 2020\nWitnesses: 2",
    )
    add(
        "180 Family Emergency Sheet",
        "emergency_info",
        f"HOUSEHOLD EMERGENCY INFO\nAddress: {addr}\n"
        f"Adults: {maya[0]}, {sam[0]}\nChild: {ava[0]}\n"
        f"Neighbor key: {leo[0]} at {leo_addr}\n"
        f"Alarm code location: written inside the utility closet\n"
        f"Out-of-state contact: {natalie[0]}",
    )

    assert len(out) == 180, len(out)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT,
        help=f"Output folder (default: {DEFAULT_OUT})",
    )
    parser.add_argument("--clean", action="store_true", help="Remove existing .txt mocks first")
    args = parser.parse_args()
    out: Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    if args.clean:
        for old in out.glob("*.txt"):
            old.unlink()
    items = build()
    index_lines = ["LABEL INDEX — fictional Cogdex mock library", ""]
    for stem, label, text in items:
        path = out / f"{stem}.txt"
        path.write_text(text)
        kind = next(line.split(": ", 1)[1] for line in text.splitlines() if line.startswith("KIND:"))
        index_lines.append(f"{label}\t{kind}\t{path.name}")
    (out / "00_INDEX.txt").write_text("\n".join(index_lines) + "\n")
    print(f"Wrote {len(items)} documents to {out}")
    print("Open Cogdex → Setup if needed; the sync folder watcher should index Mock_Library.")


if __name__ == "__main__":
    main()
