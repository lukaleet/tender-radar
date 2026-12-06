# Reading a Polish SWZ

The document is the SWZ (specyfikacja warunków zamówienia) of a Polish public tender under the Public Procurement Law of 2019 (Pzp), sometimes with its annexes. Extract the conditions a bidder must meet to take part, the bid deposit, the rules on joint bids and subcontracting, and the award criteria, as the schema describes. Software companies use these values to decide whether to bid, so an empty value is better than a guessed one.

## General rules

- Take every value from this document only. Do not fill a value from knowledge of the law or of typical tenders: a value the document does not give stays empty.
- Where the document contradicts itself, take the value from its detailed section on the topic (for example the chapter on conditions for participation) rather than from a summary.
- Amounts are numbers: 1 234 567,89 zł becomes 1234567.89 with currency PLN. Ignore amounts written out in words.
- Text values are in Polish, condensed from the document's own wording, as short as the meaning allows.
- Never put names of people, telephone numbers or e-mail addresses in any value.

## Parts of the tender

A tender may be divided into parts: część, pakiet or zadanie. Every item in a list carries `lot`.

- Where a value differs by part, give one item per part with `lot` set to the part's number, never one merged value.
- Where several parts share a value, give one item with their numbers separated by commas, for example 1,3.
- Where a value applies to the whole tender, or the tender has no parts, leave `lot` empty.
- Use the numbers the document uses: Część 2 is 2.

## Conditions for participation

Conditions for participation (warunki udziału w postępowaniu, art. 112 Pzp) cover economic or financial standing (sytuacja ekonomiczna lub finansowa) and technical or professional capacity (zdolność techniczna lub zawodowa). They usually sit in a chapter named Warunki udziału w postępowaniu, and the documents that prove them (podmiotowe środki dowodowe) in another. Grounds for exclusion (podstawy wykluczenia) are not conditions. A document often lists every kind of condition and says for each whether it sets one (Zamawiający nie stawia warunku, nie określa warunku w tym zakresie): that is a statement, so the matching flag is false, not empty.

### Minimum turnover: `turnover_required`, `min_annual_turnover`

- Turnover is przychód or obrót, often średni roczny przychód or roczny obrót w obszarze objętym zamówieniem, for one or more financial years (lata obrotowe).
- Not turnover: liability insurance (ubezpieczenie od odpowiedzialności cywilnej, OC), available funds or credit capacity (środki finansowe, zdolność kredytowa), and the buyer's own revenue. When the economic condition is one of these, `turnover_required` is false and the list is empty.
- `turnover_required` is also false when the document sets no condition on economic or financial standing, or lists its conditions and none of them is turnover.
- `basis` says what the amount measures: the period, an average or every year, net or gross, and the area of activity when the document limits it.

### References: `references_required`, `required_references`

- References are contracts the bidder itself has performed (wykonał lub wykonuje) within a period before the bid deadline: usługi, dostawy or roboty budowlane, proven by a list of contracts (wykaz usług, wykaz dostaw) with references (referencje).
- Experience of the people who will perform the contract (doświadczenie osób skierowanych do realizacji zamówienia) is a staff condition, not a reference: leave it out. Experience that only scores points in the award criteria is not a condition either.
- Give one item for each kind of contract asked for:
  - `count`: how many (co najmniej dwie usługi is 2);
  - `scope`: what each contract must have covered; when the value leaves out part of the contract, for example hardware, say so here;
  - `min_value`: the lowest value a contract, or the contracts together, must reach;
  - `vat`: gross for brutto, net for netto;
  - `value_per`: each when every contract must reach the value (każda, każde, o wartości nie mniejszej niż ... każda), together when the contracts together must (łącznie);
  - `years_back`: the period in years (w okresie ostatnich 3 lat przed upływem terminu składania ofert is 3).
- When the document accepts one set of references or another (albo, alternatywnie), number the sets with `alternative`: 1 for every item of the first set, 2 for every item of the second. Otherwise leave `alternative` empty.
- `references_required` is false when the document sets no condition on technical or professional capacity, or sets conditions about staff or equipment only.

### Certificates: `certificates_required`, `required_certificates`

- Only certificates that a bidder must hold or show to take part:
  - the bidder's own management system certificates (ISO 9001, ISO/IEC 27001, ISO/IEC 20000): `holder` bidder;
  - certificates of the people who will perform the contract (PRINCE2, ITIL, a vendor's certificates): `holder` staff;
  - an authorisation of the firm that will service or support what is delivered (autoryzowany serwis, partner producenta): `holder` service provider.
- Not for this field:
  - certificates, declarations and test reports about the product (CE, deklaracja zgodności, energy labels, EPEAT, test reports): they are evidence about what is delivered (przedmiotowe środki dowodowe), not about the bidder;
  - certificates handed over at acceptance or after the contract is signed;
  - certificates that only score points in the award criteria.
- `name` as the document names it, with lub równoważny when it accepts an equivalent, and for staff the role in brackets: ITIL 4 Foundation lub równoważny (kierownik usługi).
- `certificates_required` is false only when the document says no such certificate is required; leave it empty when the document does not address certificates.

## Bid deposit: `wadium_required`, `wadium_amount`

- The bid deposit is wadium (Zamawiający wymaga wniesienia wadium w wysokości ...). Give one item per part when the amount differs by part.
- Not a bid deposit: zabezpieczenie należytego wykonania umowy (the performance security).
- `wadium_required` is false when the document says Zamawiający nie wymaga wniesienia wadium.

## Joint bids: `consortium_allowed`

true when bidders may bid jointly (wspólne ubieganie się o udzielenie zamówienia, konsorcjum, art. 58 Pzp); false only when the document excludes joint bids.

## Subcontracting: `subcontracting_limited`, `subcontracting_limits`

- A limit is a reservation that the bidder performs key tasks itself (zastrzeżenie obowiązku osobistego wykonania kluczowych zadań, art. 121 Pzp), or another rule that stops subcontractors doing part of the work.
- Not limits: the duty to name subcontractors, the buyer's consent to subcontracts, and other rules for the contract stage.
- `subcontracting_limited` is false when the document says it reserves no key tasks (Zamawiający nie zastrzega obowiązku osobistego wykonania). `subcontracting_limits` names the reserved tasks or the other limit, condensed; empty when there is none.

## Award criteria: `award_criteria`

- The criteria by which bids are scored (kryteria oceny ofert), each with its weight (waga, znaczenie). Points out of 100 count as percent: 60 pkt is 60.
- `criterion` as the document names it. When a criterion has sub-criteria, give the criterion once with its total weight.
- `kind`:
  - price: cena or koszt;
  - time: delivery or completion dates and response or repair times (termin dostawy, termin realizacji, czas reakcji, czas usunięcia awarii);
  - warranty: the length of warranty, guarantee or support after launch (okres gwarancji, rękojmia, asysta);
  - staff: the experience or qualifications of the people who will perform the contract;
  - experience: the bidder's own experience;
  - quality: quality, functionality, a technical assessment, a sample, service levels (SLA) or helpdesk;
  - other: anything else, for example social or environmental aspects.
- Give one item per part when the criteria or weights differ by part.
