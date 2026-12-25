import SwiftUI

struct FoldersView: View {
    @Environment(TrainerViewModel.self) private var model
    @State private var newFolderName = ""
    @State private var folderToDelete: Folder?

    var body: some View {
        Group {
            if let open = model.openFolder {
                FolderDetailView(folder: open)
            } else {
                folderList
            }
        }
        .task { await model.loadFolders() }
        .confirmationDialog("Delete folder «\(folderToDelete?.name ?? "")»?",
                            isPresented: Binding(get: { folderToDelete != nil },
                                                 set: { if !$0 { folderToDelete = nil } })) {
            Button("Delete", role: .destructive) {
                if let folder = folderToDelete {
                    Task { await model.deleteFolder(folder) }
                }
                folderToDelete = nil
            }
            Button("Cancel", role: .cancel) { folderToDelete = nil }
        }
    }

    private var folderList: some View {
        List {
            Section("My folders") {
                if model.folders.isEmpty {
                    Text("No folders yet")
                        .foregroundStyle(.secondary)
                }
                ForEach(model.folders) { folder in
                    HStack(spacing: 12) {
                        Button {
                            Task { await model.openFolder(folder) }
                        } label: {
                            HStack {
                                Text(folder.name)
                                if folder.isSystem {
                                    Text("automatic")
                                        .font(.caption)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(.secondary.opacity(0.15), in: Capsule())
                                }
                                Spacer()
                                Text("\(folder.n) words")
                                    .foregroundStyle(.secondary)
                                Image(systemName: "chevron.right")
                                    .font(.caption)
                                    .foregroundStyle(.secondary)
                            }
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)

                        Button {
                            folderToDelete = folder
                        } label: {
                            Image(systemName: "trash")
                                .foregroundStyle(.red)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 4)
                        }
                        .buttonStyle(.plain)
                    }
                    .listRowInsets(EdgeInsets(top: 10, leading: 16, bottom: 10, trailing: 16))
                }
            }
            Section("New folder") {
                HStack {
                    TextField("Folder name", text: $newFolderName)
                    Button("Create") {
                        let name = newFolderName.trimmingCharacters(in: .whitespaces)
                        guard !name.isEmpty else { return }
                        newFolderName = ""
                        Task { await model.createFolder(name: name) }
                    }
                    .disabled(newFolderName.trimmingCharacters(in: .whitespaces).isEmpty)
                }
            }
        }
        .overlay {
            if model.isLoadingFolders && model.folders.isEmpty {
                ProgressView()
            }
        }
    }
}

struct FolderDetailView: View {
    @Environment(TrainerViewModel.self) private var model
    let folder: Folder
    @State private var query = ""

    var body: some View {
        VStack(spacing: 0) {
            // Action buttons live outside the List: SwiftUI centers Button
            // rows inside Lists, which made them float mid-row.
            VStack(spacing: 10) {
                Button {
                    Task { await model.drillOpenFolder() }
                } label: {
                    Label("Train this folder", systemImage: "play.fill")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 10)
                }
                .buttonStyle(.borderedProminent)
                .disabled(model.folderWords.isEmpty)

                if model.folderWords.isEmpty {
                    Text("No words in this folder yet — add some below.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }

                Button("← Back to folders") {
                    model.openFolder = nil
                    model.folderWords = []
                    model.searchResults = []
                    query = ""
                }
                .font(.subheadline)
            }
            .padding(.horizontal, 16)
            .padding(.top, 12)
            .padding(.bottom, 4)

            List {
            Section("Words (\(model.folderWords.count))") {
                if model.folderWords.isEmpty {
                    Text("No words yet — search below to add some")
                        .foregroundStyle(.secondary)
                }
                ForEach(model.folderWords) { word in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(word.lemma).fontWeight(.semibold)
                                GenderBadge(gender: word.gender)
                                if word.amb {
                                    Text("amb").font(.caption2).padding(.horizontal, 5).padding(.vertical, 2)
                                        .background(.orange.opacity(0.2), in: Capsule())
                                }
                                if word.conflict != 0 {
                                    Text("gender unclear").font(.caption2).padding(.horizontal, 5).padding(.vertical, 2)
                                        .background(.yellow.opacity(0.3), in: Capsule())
                                }
                            }
                            Text("rank \(word.freqRank), \(word.cefr ?? "—"), \(word.rules) rules")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button {
                            Task { await model.removeWordFromOpenFolder(word) }
                        } label: {
                            Image(systemName: "xmark.circle")
                                .foregroundStyle(.secondary)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 4)
                        }
                        .buttonStyle(.plain)
                    }
                    .listRowInsets(EdgeInsets(top: 8, leading: 16, bottom: 8, trailing: 16))
                }
            }

            Section("Search words") {
                HStack {
                    TextField("Search lemma…", text: $query)
                        .onSubmit { Task { await model.searchWords(query) } }
                    Button("Search") {
                        Task { await model.searchWords(query) }
                    }
                }
                ForEach(model.searchResults) { word in
                    HStack {
                        VStack(alignment: .leading, spacing: 2) {
                            HStack {
                                Text(word.lemma).fontWeight(.semibold)
                                GenderBadge(gender: word.gender)
                            }
                            Text("rank \(word.freqRank), \(word.cefr ?? "—")\(word.status != "ok" ? ", excluded: \(word.status)" : "")")
                                .font(.caption)
                                .foregroundStyle(.secondary)
                        }
                        Spacer()
                        Button("Add") {
                            Task { await model.addSearchResultToOpenFolder(word) }
                        }
                    }
                }
            }
            }
        }
    }
}

struct GenderBadge: View {
    let gender: String

    var body: some View {
        Text(label)
            .font(.caption2.bold())
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.15), in: Capsule())
            .foregroundStyle(color)
    }

    private var label: String {
        switch gender {
        case "m": return "der"
        case "f": return "die"
        case "n": return "das"
        default: return gender
        }
    }

    private var color: Color {
        switch gender {
        case "m": return .blue
        case "f": return .red
        case "n": return .green
        default: return .secondary
        }
    }
}
