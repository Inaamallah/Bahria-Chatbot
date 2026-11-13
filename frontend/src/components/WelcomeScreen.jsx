const SUGGESTIONS = [
  { title: "Fees", question: "What is the fee for BS Computer Science at the Karachi campus?" },
  { title: "Admissions", question: "When do admissions open for the next semester?" },
  { title: "Eligibility", question: "What is the eligibility for the BBA programme?" },
  { title: "Programmes", question: "Which engineering programmes does Bahria University offer?" },
  { title: "Calendar", question: "When do the final exams start this semester?" },
  { title: "Contact", question: "How can I contact the admissions office in Islamabad?" },
];

export default function WelcomeScreen({ onPick }) {
  return (
    <div className="welcome">
      <img className="welcome-logo" src="/bu-logo.png" alt="Bahria University logo" />
      <h1>Assalam-o-Alaikum! I'm BU InfoBot.</h1>
      <p className="welcome-lead">
        Ask me about admissions, fees, programmes, the academic calendar or contacts at Bahria University. I answer
        from the university's own web pages and show you where each fact comes from. You can ask in English, Urdu
        or Roman Urdu.
      </p>
      <div className="suggestions">
        {SUGGESTIONS.map((s) => (
          <button type="button" key={s.title} className="suggestion" onClick={() => onPick(s.question)}>
            <span className="suggestion-title">{s.title}</span>
            <span className="suggestion-question">{s.question}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
