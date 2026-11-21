"""Workplace lead-ins for the 51 questions whose answer is a fact (45 knowledge questions and the 6 cultures
questions with regional handling). Drafted with Claude in conversation on 2026-10-28 at the direction of
Ittehad Hasnat Sian (prompt record: issip-prompt-record.md#leadin).

A version = ROLE[sector][stage] + LEAD[qid][sector] (with {who} = WHO[sector][stage]) + the plain question.
The options, the correct answer and the hint are never changed, so the answer stays true (R-11).
A lead-in sets the scene only: it must not hint at the answer or add facts the question relies on."""

ROLE = {
    "industry":   {"early": "You are an analyst at a technology services company.",
                   "mid":   "You manage a product team at a technology services company.",
                   "late":  "You are a senior executive at a technology services company."},
    "academia":   {"early": "You are a graduate assistant at a university.",
                   "mid":   "You direct a research center at a university.",
                   "late":  "You are a dean at a university."},
    "government": {"early": "You are a policy analyst at a public agency.",
                   "mid":   "You manage a program at a public agency.",
                   "late":  "You lead a public agency."},
}
WHO = {
    # Early career says co-workers / collaborators, not manager / advisor / supervisor (ISSIP review, Jim Spohrer, 2026-11-08).
    "industry":   {"early": "your co-workers", "mid": "your team", "late": "your board"},
    "academia":   {"early": "your collaborators", "mid": "your faculty", "late": "the provost"},
    "government": {"early": "your co-workers", "mid": "your staff", "late": "elected officials"},
}
SETTING = {"industry": "Technology services company", "academia": "University", "government": "Public agency"}

# qid: (industry, academia, government)
LEAD = {
"Q002": ("Your company is designing a new service for business clients, and you need to explain marketing's role to {who}.",
         "Your university is creating a new service for partner companies, and you need to explain marketing's role to {who}.",
         "Your agency is creating a new service for business clients, and you need to explain marketing's role to {who}."),
"Q012": ("You are writing a short guide on service for {who} before a client workshop.",
         "You are writing a short guide on service science for {who} before a new course starts.",
         "You are writing a short guide on service for {who} before a review of public services."),
"Q013": ("You are sorting new service ideas for {who} and want to use the terms ISSIP members use.",
         "You are framing a study for {who} on how service innovations are described.",
         "You are reviewing proposals for new public services and want to brief {who} in ISSIP's terms."),
"Q014": ("You are planning a training path for {who} based on T-shaped skills.",
         "You are planning a course outline based on T-shaped skills, and you are briefing {who}.",
         "You are planning staff training based on T-shaped skills, and you are briefing {who}."),
"Q015": ("You want to point {who} to a marketing group that focuses on service.",
         "You are listing service research groups for {who} to join.",
         "You are looking for expert networks on service marketing to support {who}."),
"Q016": ("You want to point {who} to an operations research group with a service science section.",
         "You are listing societies and journals in service science for {who}.",
         "You are looking for operations research experts to advise {who} on public services."),
"Q017": ("You want to connect {who} with a global service design community.",
         "You are listing design communities for {who} to join.",
         "You are looking for a service design network to help {who} redesign public services."),
"Q018": ("You are preparing a short history of service science for {who}.",
         "You are preparing a short history of service science for {who} for a new seminar.",
         "You are writing a short brief on service science for {who}."),
"Q023": ("Your company is pitching a service to a bank, and you are briefing {who} on how finance experts see their field.",
         "You are preparing a case on banking systems for {who}.",
         "You are briefing {who} on how finance experts see banking before a review of financial rules."),
"Q024": ("Your company is building a service for hospitals, and you are briefing {who} on how health experts see the system.",
         "You are preparing a briefing on health systems for {who}.",
         "You are briefing {who} on how experts see the health system before a public health review."),
"Q025": ("Your company is upgrading a plant, and you are explaining the goal to {who}.",
         "You are preparing a briefing on Industry 4.0 for {who}.",
         "Your agency funds factory upgrades, and you are briefing {who} on the goal."),
"Q026": ("You are making the case to {who} for more customer research before a launch.",
         "You are making the case to {who} for asking students before a campus service changes.",
         "You are making the case to {who} for asking residents before a public service changes."),
"Q027": ("You are sorting your company's operations into groups for {who} with the Systems Disciplines Matrix.",
         "You are preparing a briefing on the Systems Disciplines Matrix for {who}.",
         "You are sorting your region's public systems into groups for {who} with the Systems Disciplines Matrix."),
"Q028": ("Your company sells AI tools to hospitals, and you are briefing {who} on how clinical work is changing.",
         "You are preparing a talk on AI in medicine for {who}.",
         "You are briefing {who} on AI in public hospitals."),
"Q029": ("Your company is building imaging software, and you are briefing {who}.",
         "You are reviewing AI imaging research for {who}.",
         "You are preparing guidance on AI in medical imaging for {who}."),
"Q030": ("Your company wants a German research partner, and you are making a list for {who}.",
         "You are looking for a German research partner for {who}.",
         "You are looking for a German research body to advise {who} on service innovation."),
"Q031": ("Your company wants a Japanese partner to back a joint project, and you are briefing {who}.",
         "You are looking for Japanese research support for {who}.",
         "You are briefing {who} on how Japan supports science and technology."),
"Q032": ("Your company is joining a health-tech project abroad, and you are reviewing this case with {who}:",
         "Your university is joining a health-tech project abroad, and you are reviewing this case with {who}:",
         "Your agency is joining a health-tech project abroad, and you are reviewing this case with {who}:"),
"Q033": ("Your company wants to fund a youth music program, and you are briefing {who}.",
         "You are preparing a case on music and social change for {who}.",
         "Your agency is planning a youth music program, and you are briefing {who} on models that work."),
"Q034": ("Your company is choosing a youth program to support, and you are briefing {who}.",
         "You are preparing a case on music education for {who}.",
         "You are studying youth programs that fight poverty for {who}."),
"Q035": ("Your company is opening an office in Japan, and you are briefing {who} on service culture.",
         "You are preparing a briefing on Japanese service culture for {who}.",
         "Your agency is hosting a trade visit from Japan, and you are briefing {who}."),
"Q036": ("Your company is expanding in India, and you are briefing {who} on its service economy.",
         "You are preparing a briefing on India's service economy for {who}.",
         "You are briefing {who} on India's service economy before a trade mission."),
"Q037": ("Your company is planning its mobile app strategy, and you are briefing {who}.",
         "You are preparing a briefing on super-apps for {who}.",
         "Your agency is planning digital public services, and you are briefing {who} on super-apps."),
"Q038": ("Your company is choosing a payment system for its stores, and you are briefing {who}.",
         "You are preparing a briefing on mobile payments for {who}.",
         "Your agency is studying digital payments for small businesses, and you are briefing {who}."),
"Q039": ("Your company is planning online sales, and you are briefing {who} on live-stream shopping.",
         "You are preparing a briefing on online shopping trends for {who}.",
         "You are briefing {who} on new online shopping trends before a consumer protection review."),
"Q040": ("Your company is adding AI tools for its staff, and you are briefing {who}.",
         "Your university is adding AI tools for teaching, and you are briefing {who}.",
         "Your agency is adding AI tools for its staff, and you are briefing {who}."),
"Q041": ("Your company is launching an AI service, and you are preparing a short guide for {who}.",
         "Your university is launching an AI advising service, and you are preparing a guide for {who}.",
         "Your agency is launching an AI service for residents, and you are preparing a guide for {who}."),
"Q042": ("Your company is planning where to run its services, and you are briefing {who}.",
         "Your university is planning where to run its online services, and you are briefing {who}.",
         "Your agency is planning where to run its online services, and you are briefing {who}."),
"Q044": ("Your company uses AI to screen loan requests, and you are briefing {who}.",
         "Your university uses AI to sort applications, and you are briefing {who}.",
         "Your agency uses AI to sort benefit claims, and you are briefing {who}."),
"Q045": ("Your company is reviewing customer comments with AI, and you are briefing {who}.",
         "You are using AI to study student feedback, and you are briefing {who}.",
         "Your agency is using AI to study public comments, and you are briefing {who}."),
"Q046": ("Your company is building a forecasting model, and you are briefing {who}.",
         "You are reviewing a machine learning study for {who}.",
         "Your agency is testing a model that forecasts demand for services, and you are briefing {who}."),
"Q047": ("Your company is building a chatbot, and you are briefing {who} on how it reads text.",
         "You are preparing a briefing on language AI for {who}.",
         "Your agency is building a chatbot for residents, and you are briefing {who}."),
"Q048": ("Your company uses AI to make decisions for clients, and you are briefing {who}.",
         "You are preparing a briefing on AI ethics for {who}.",
         "Your agency uses AI to help decide cases, and you are briefing {who}."),
"Q049": ("Your company is adding sensors to its products, and you are briefing {who}.",
         "Your university is adding smart sensors to its buildings, and you are briefing {who}.",
         "Your agency is adding smart sensors to street lights, and you are briefing {who}."),
"Q050": ("Your company is starting a new service project, and you are explaining agile work to {who}.",
         "Your university is starting a new service project, and you are explaining agile work to {who}.",
         "Your agency is starting a new service project, and you are explaining agile work to {who}."),
"Q051": ("You are running a design thinking session with {who} on a new customer service.",
         "You are running a design thinking session with {who} on a campus service.",
         "You are running a design thinking session with {who} on a public service."),
"Q052": ("Your company wants to improve its support service with data, and you are briefing {who}.",
         "Your university wants to improve its advising service with data, and you are briefing {who}.",
         "Your agency wants to improve a public service with data, and you are briefing {who}."),
"Q054": ("Your company is planning how to find new service ideas, and you are briefing {who}.",
         "Your university is planning how to find new service ideas, and you are briefing {who}.",
         "Your agency is planning how to find new ideas for public services, and you are briefing {who}."),
"Q055": ("Your company has drawn a customer journey map, and you are planning next steps with {who}.",
         "Your university has mapped the student journey, and you are planning next steps with {who}.",
         "Your agency has mapped the resident journey for a permit, and you are planning next steps with {who}."),
"Q057": ("Your company sells software and is thinking about becoming a platform, and you are briefing {who}.",
         "Your university is planning a platform for research partners, and you are briefing {who}.",
         "Your agency is planning a platform for local service providers, and you are briefing {who}."),
"Q058": ("Your company is changing how it serves customers, and you are briefing {who} on the risks.",
         "Your university is changing how it serves students, and you are briefing {who} on the risks.",
         "Your agency is changing how it serves residents, and you are briefing {who} on the risks."),
"Q059": ("You are planning leadership training for new managers with {who}.",
         "You are planning leadership training for new lab leads with {who}.",
         "You are planning leadership training for new supervisors with {who}."),
"Q071": ("Your company is starting a new service project, and you are planning the first steps with {who}.",
         "Your university is redesigning a student service, and you are planning the first steps with {who}.",
         "Your agency is redesigning a service for residents, and you are planning the first steps with {who}."),
"Q072": ("Customers complain about one step of your company's service, and you are briefing {who}.",
         "Students complain about one step of course registration, and you are briefing {who}.",
         "Residents complain about one step of a permit process, and you are briefing {who}."),
"Q073": ("Your company sells equipment, and you are rethinking its offer with {who}.",
         "You are preparing a briefing on Service-Dominant Logic for {who}.",
         "Your agency buys equipment for public services, and you are rethinking the contracts with {who}."),
"Q074": ("Your company is testing a new service idea, and you are briefing {who}.",
         "Your university is testing a new student service idea, and you are briefing {who}.",
         "Your agency is testing a new service idea for residents, and you are briefing {who}."),
"Q075": ("Your company is developing a new service, and you are setting up the team's way of working with {who}.",
         "Your university is developing a new service, and you are setting up the team's way of working with {who}.",
         "Your agency is developing a new service, and you are setting up the team's way of working with {who}."),
"Q097": ("Your company collects a lot of customer data, and you are planning how to use it with {who}.",
         "Your university collects a lot of student data, and you are planning how to use it with {who}.",
         "Your agency collects a lot of service data, and you are planning how to use it with {who}."),
"Q098": ("Your company is launching a new technology that needs many partners, and you are briefing {who}.",
         "Your university is launching a new technology with many partners, and you are briefing {who}.",
         "Your agency is launching a new technology with many partners, and you are briefing {who}."),
"Q099": ("Your company runs a critical payment service, and you are planning for outages with {who}.",
         "Your university runs critical online systems, and you are planning for outages with {who}.",
         "Your agency runs critical emergency services, and you are planning for outages with {who}."),
"Q100": ("Your company is adding robotic arms to its warehouse, and you are briefing {who}.",
         "You are preparing a briefing on Service-Dominant Logic for {who}.",
         "Your agency is adding robots to its supply warehouse, and you are briefing {who}."),
}
SECTORS = ("industry", "academia", "government")
STAGES = ("early", "mid", "late")


# Changes after the ISSIP review (2026-11-05 to 11-09), applied 2026-11-13:
# a task sentence for one sector and stage that replaces the shared one (Christine Ouyang: scenario not suitable) ...
STAGE_LEAD = {
    ("Q058", "academia", "early"): "Your lab is changing how it trains new students, and you are helping {who} plan the change.",
    ("Q058", "academia", "late"): "Your college is merging two departments, and you are briefing {who} on why the change could fail.",
}
# ... and lead-ins withdrawn: these sets get the plain question instead (Christine Ouyang: 'remove this scenario').
WITHDRAWN = {("Q059", "industry", "late"), ("Q059", "academia", "late"), ("Q059", "government", "late")}


def leadin(qid, sector, stage):
    """The sentence(s) placed before the question for this sector and stage, or '' if the question has none."""
    if qid not in LEAD or (qid, sector, stage) in WITHDRAWN:
        return ""
    task = STAGE_LEAD.get((qid, sector, stage), LEAD[qid][SECTORS.index(sector)]).replace("{who}", WHO[sector][stage])
    return f"{ROLE[sector][stage]} {task}"


def with_leadin(qid, sector, stage, stem):
    lead = leadin(qid, sector, stage)
    return f"{lead} {stem}" if lead else stem
